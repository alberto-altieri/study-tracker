// The data file: where it is, reading and tidying it, and saving every change safely (a whole new file that takes
// the place of the old one, and a backup once a day).

package main

import (
	"errors"
	"math"
	"os"
	"os/user"
	"path/filepath"
	"runtime"
	"sort"
	"strconv"
	"strings"
	"time"
	"unicode"
	"unicode/utf8"
)

const windows = runtime.GOOS == "windows"

// ---- paths -----------------------------------------------------------------------------------------------------

func isSep(c byte) bool { return c == '/' || (windows && c == '\\') }

// pathTidy writes a path the way Python's pathlib does: runs of separators become one, "." parts and a trailing
// separator go. With fold, a ".." also takes away the part before it, as Path.resolve() does for parts that do not
// exist.
func pathTidy(p string, fold bool) string {
	sep := byte('/')
	if windows {
		sep = '\\'
	}
	var out []byte
	i := 0
	if windows && len(p) >= 2 && p[1] == ':' && ((p[0] >= 'A' && p[0] <= 'Z') || (p[0] >= 'a' && p[0] <= 'z')) {
		out = append(out, p[0], ':') // a drive
		i = 2
		if i < len(p) && isSep(p[i]) {
			out = append(out, sep)
		}
	} else if len(p) >= 3 && isSep(p[0]) && isSep(p[1]) && !isSep(p[2]) {
		out = append(out, sep, sep) // exactly two at the start stay (\\server\share on Windows)
	} else if len(p) == 2 && isSep(p[0]) && isSep(p[1]) && !windows {
		out = append(out, sep, sep)
	} else if len(p) > 0 && isSep(p[0]) {
		out = append(out, sep)
	}
	head := len(out) // the drive or the root: ".." cannot go above it
	var starts []int
	for i < len(p) {
		for i < len(p) && isSep(p[i]) {
			i++
		}
		s := i
		for i < len(p) && !isSep(p[i]) {
			i++
		}
		part := p[s:i]
		if part == "" || part == "." {
			continue
		}
		if fold && part == ".." {
			if len(starts) > 0 {
				out = out[:starts[len(starts)-1]]
				starts = starts[:len(starts)-1]
			}
			continue
		}
		starts = append(starts, len(out))
		if len(out) > head {
			out = append(out, sep)
		}
		out = append(out, part...)
	}
	if len(out) == 0 {
		return "."
	}
	return string(out)
}

// resolvePath is Path.resolve(): absolute, with links followed where the files exist.
func resolvePath(p string) string {
	abs, err := filepath.Abs(p)
	if err != nil {
		abs = p
	}
	if real, err := filepath.EvalSymlinks(abs); err == nil {
		if r, err := filepath.Abs(real); err == nil {
			return r
		}
	}
	dir, name := filepath.Split(abs)
	if real, err := filepath.EvalSymlinks(dir); err == nil {
		return filepath.Join(real, name)
	}
	return pathTidy(abs, true) // nothing of it exists
}

// samePath: whether two resolved paths name the same file (on Windows a name is the same in capitals).
func samePath(a, b string) bool {
	if windows {
		return strings.EqualFold(a, b)
	}
	return a == b
}

func homeDir() string {
	if windows {
		if h := os.Getenv("USERPROFILE"); h != "" {
			return h
		}
		return os.Getenv("HOMEDRIVE") + os.Getenv("HOMEPATH")
	}
	if h := os.Getenv("HOME"); h != "" {
		return h
	}
	if u, err := user.Current(); err == nil {
		return u.HomeDir
	}
	return ""
}

// pyIsSpace is Python's str.isspace() for one character.
func pyIsSpace(r rune) bool { return unicode.IsSpace(r) || (r >= 0x1c && r <= 0x1f) }

func pyStrip(s string) string { return strings.TrimFunc(s, pyIsSpace) }

// typedPath is the path somebody typed into a form: quotes around it are taken off and ~ stands for the home folder.
func typedPath(text string) string {
	p := strings.Trim(text, "\"'")
	if strings.HasPrefix(p, "~") {
		end := 1
		for end < len(p) && !isSep(p[end]) {
			end++
		}
		home := ""
		if end == 1 {
			home = homeDir()
		} else if !windows {
			if u, err := user.Lookup(p[1:end]); err == nil {
				home = u.HomeDir
			}
		}
		if home != "" {
			p = home + p[end:]
		}
	}
	return pathTidy(p, false)
}

// stemOf is Path.stem: the name without its last suffix.
func stemOf(name string) string {
	if i := strings.LastIndexByte(name, '.'); i > 0 && i < len(name)-1 {
		return name[:i]
	}
	return name
}

// replaceFile is os.replace, but a virus scanner or a file-syncing program that holds the file for a moment (on
// Windows) gets about a second to let go of it.
func replaceFile(temp, path string) error {
	var err error
	for _, wait := range []int{20, 40, 80, 160, 320, 320, 320, 0} {
		if err = os.Rename(temp, path); err == nil || !windows || wait == 0 {
			return err
		}
		time.Sleep(time.Duration(wait) * time.Millisecond)
	}
	return err
}

// ---- the data --------------------------------------------------------------------------------------------------

// DataError: the data file cannot be used. Nothing is ever written over it in that case.
type DataError struct{ msg string }

func (e *DataError) Error() string { return e.msg }

func blankData() *J {
	d := jObj()
	d.set("rev", jInt(0))
	d.set("version", jInt(Version))
	d.set("subjects", jArr())
	d.set("sessions", jArr())
	d.set("timer", jNull())
	return d
}

// num is a number that is not negative, or 0.
func num(x *J) *J {
	if x.isNum() && x.num() >= 0 {
		return x
	}
	return jInt(0)
}

// whole is num, and a float without a fraction becomes a whole number.
func whole(x *J) *J {
	n := num(x)
	if n.K == JFloat && n.F < 9e18 && n.F == math.Floor(n.F) {
		return jInt(int64(n.F))
	}
	return n
}

func knownID(subjects []*J, id string) bool {
	for _, s := range subjects {
		if s.get("id").text() == id {
			return true
		}
	}
	return false
}

// normalize tidies loaded or imported data, in place. Anything this version does not use is carried along untouched.
func normalize(d *J, nowMS float64) {
	var subjects, sessions []*J
	if src := d.get("subjects"); src.isArr() {
		for _, x := range src.A {
			if !x.isObj() {
				continue
			}
			dv, difficulty := x.get("difficulty"), int64(0)
			if dv.isStr() {
				// the number its digits spell, however long: past the leading zeros, one digit at most
				if s := strings.TrimLeft(pyStrip(dv.S), "0"); isDigits(pyStrip(dv.S)) && len(s) <= 1 {
					difficulty, _ = strconv.ParseInt("0"+s, 10, 64)
				}
			} else if v := dv.num(); dv.isNum() && v < 1e9 && v > -1e9 && v == math.Floor(v) {
				difficulty = int64(dv.num())
			}
			if difficulty < 1 || difficulty > 3 {
				difficulty = 0
			}
			color, goal := num(x.get("color")), num(x.get("goalHours"))
			var c int64 // int(color) % 8: for a huge whole number only its last digits matter, as 1000 is a multiple of 8
			switch color.K {
			case JInt:
				c = color.I
			case JBig:
				last := color.S
				if len(last) > 3 {
					last = last[len(last)-3:]
				}
				c, _ = strconv.ParseInt(last, 10, 64)
			default:
				if color.F < 9e18 {
					c = int64(color.F)
				}
			}
			id, name, exam := x.get("id").text(), x.get("name").text(), x.get("examDate")
			if id == "" {
				id = uid()
			}
			if name == "" {
				name = "Untitled"
			}
			x.set("id", jStr(id))
			x.set("name", jStr(name))
			x.set("color", jInt(c%8))
			if goal.num() == 0 {
				goal = jNull()
			}
			x.set("goalHours", goal)
			if _, ok := parseDay(exam.text()); !(exam.isStr() && isDayText(exam.S) && ok) {
				exam = jNull()
			}
			x.set("examDate", exam)
			if difficulty == 0 {
				x.set("difficulty", jNull())
			} else {
				x.set("difficulty", jInt(difficulty))
			}
			subjects = append(subjects, x)
		}
	}
	ref := func(v *J) *J {
		if v.isStr() && knownID(subjects, v.S) {
			return v
		}
		return jNull()
	}
	if src := d.get("sessions"); src.isArr() {
		for _, x := range src.A {
			if !x.isObj() {
				continue
			}
			id := x.get("id").text()
			if id == "" {
				id = uid()
			}
			x.set("id", jStr(id))
			x.set("subjectId", ref(x.get("subjectId")))
			x.set("start", whole(x.get("start")))
			x.set("seconds", num(x.get("seconds")))
			if x.get("start").num() > 0 {
				sessions = append(sessions, x)
			}
		}
	}
	timer := jNull()
	if t := d.get("timer"); t.isObj() && len(t.Keys) > 0 {
		started, first := whole(t.get("startedAt")), whole(t.get("firstStart"))
		if started.num() == 0 {
			started = jNull()
		}
		t.set("subjectId", ref(t.get("subjectId")))
		t.set("accumulated", num(t.get("accumulated")))
		t.set("startedAt", started)
		switch {
		case first.num() != 0:
		case !started.isNull():
			first = started
		default:
			first = jInt(int64(nowMS))
		}
		t.set("firstStart", first)
		timer = t
	}
	rev := num(d.get("rev"))
	if rev.K != JInt {
		rev = jInt(0)
		if r := d.get("rev"); r != nil && r.K == JFloat && r.F >= 0 && r.F < 9e18 {
			rev = jInt(int64(r.F))
		}
	}
	d.set("version", jInt(Version))
	d.set("rev", rev)
	d.set("subjects", jArr(subjects...))
	d.set("sessions", jArr(sessions...))
	d.set("timer", timer)
	if th := d.get("theme"); !(th.isStr() && (th.S == "light" || th.S == "dark")) {
		d.del("theme")
	}
}

// ---- the store -------------------------------------------------------------------------------------------------

// Store reads and writes the data file. Every change is applied to what is on disk right now, so a change made by
// another window (or by a web edition) is never overwritten.
type Store struct {
	Path, Dir, Backups, Temp, Stem string
	now                            func() float64
}

func newStore(path string, now func() float64) *Store {
	dir, stem := filepath.Dir(path), stemOf(filepath.Base(path))
	return &Store{Path: path, Dir: dir, Backups: filepath.Join(dir, "study_backups"), Temp: filepath.Join(dir, stem+".tmp"),
		Stem: stem, now: now}
}

// Stamp tells when the file was changed: whether it exists, its size and its time.
type Stamp struct {
	ok          bool
	size, mtime int64
}

func (s *Store) stamp() Stamp {
	if fi, err := os.Stat(s.Path); err == nil {
		return Stamp{true, fi.Size(), fi.ModTime().UnixNano()}
	}
	return Stamp{}
}

// loadRaw reads the file as it is (the web looks send it to the page like that), or the data of an empty log. The
// console look also refuses a file from a newer version (the page itself takes care of that in the web looks).
func (s *Store) loadRaw(checkVersion bool) (*J, error) {
	raw, err := os.ReadFile(s.Path)
	if errors.Is(err, os.ErrNotExist) {
		return blankRaw(), nil
	}
	if err != nil {
		return nil, &DataError{s.Path + ": " + errText(err)}
	}
	d, err := parseJSON(string(raw))
	if err != nil {
		return nil, &DataError{s.Path + ": " + err.Error()}
	}
	rev, subjects, sessions := d.get("rev"), d.get("subjects"), d.get("sessions")
	if !d.isObj() || rev == nil || rev.K != JInt || !subjects.isArr() || !sessions.isArr() {
		return nil, &DataError{s.Path + " is not a Study Log data file"}
	}
	if v := d.get("version"); checkVersion && v.isNum() && v.num() > Version {
		return nil, &DataError{s.Path + " was written by a newer version of Study Log"}
	}
	return d, nil
}

func blankRaw() *J {
	d := jObj()
	d.set("rev", jInt(0))
	d.set("subjects", jArr())
	d.set("sessions", jArr())
	d.set("timer", jNull())
	return d
}

// load reads and tidies the data. A file that does not exist is an empty log.
func (s *Store) load() (*J, error) {
	if _, err := os.Stat(s.Path); errors.Is(err, os.ErrNotExist) {
		return blankData(), nil
	}
	d, err := s.loadRaw(true)
	if err != nil {
		return nil, err
	}
	normalize(d, s.now()*1000)
	return d, nil
}

// errText is what went wrong with a file, without the path (that is said separately).
func errText(err error) string {
	var pe *os.PathError
	if errors.As(err, &pe) {
		err = pe.Err
	}
	var le *os.LinkError
	if errors.As(err, &le) {
		err = le.Err
	}
	text := err.Error()
	if text != "" {
		r, size := utf8.DecodeRuneInString(text)
		text = string(unicode.ToUpper(r)) + text[size:]
	}
	return text
}

// isBackupName: the rule of the Python editions, Path.glob(stem + "-????-??-??.json"), where each ? is any one
// character (and Windows does not mind capitals).
func isBackupName(name, stem string) bool {
	pattern := []rune(stem + "-????-??-??.json")
	got := []rune(name)
	if len(got) != len(pattern) {
		return false
	}
	for i, p := range pattern {
		if p != '?' && foldName(got[i]) != foldName(p) {
			return false
		}
	}
	return true
}

func foldName(r rune) rune {
	if windows && r >= 'A' && r <= 'Z' {
		return r + 32
	}
	return r
}

// backup keeps a copy of the data as it was before the first change of the day, and the last 14 of them.
func (s *Store) backup() error {
	target := filepath.Join(s.Backups, s.Stem+"-"+todayOf(s.now()).iso()+".json")
	if _, err := os.Stat(s.Path); err != nil {
		return nil
	}
	if _, err := os.Stat(target); err == nil {
		return nil
	}
	if err := os.Mkdir(s.Backups, 0o777); err != nil && !errors.Is(err, os.ErrExist) {
		return err
	}
	raw, err := os.ReadFile(s.Path)
	if err != nil {
		return err
	}
	if err := os.WriteFile(target, raw, 0o666); err != nil {
		return err
	}
	entries, err := os.ReadDir(s.Backups)
	if err != nil {
		return nil
	}
	var mine []string
	for _, e := range entries {
		if isBackupName(e.Name(), s.Stem) {
			mine = append(mine, e.Name())
		}
	}
	sort.Slice(mine, func(a, b int) bool { // the oldest first: the names sort by their dates
		x, y := []rune(mine[a]), []rune(mine[b])
		for i := 0; i < len(x) && i < len(y); i++ {
			if foldName(x[i]) != foldName(y[i]) {
				return foldName(x[i]) < foldName(y[i])
			}
		}
		return len(x) < len(y)
	})
	for i := 0; i < len(mine)-KeepBackups; i++ {
		os.Remove(filepath.Join(s.Backups, mine[i]))
	}
	return nil
}

// write saves data: the backup of the day first, then a whole new file that takes the place of the old one.
func (s *Store) write(d *J) error {
	if err := os.MkdirAll(s.Dir, 0o777); err != nil {
		return err
	}
	if err := s.backup(); err != nil {
		return err
	}
	f, err := os.Create(s.Temp)
	if err != nil {
		return err
	}
	_, err = f.WriteString(dumpFile(d))
	if err == nil {
		err = f.Sync()
	}
	if cerr := f.Close(); err == nil {
		err = cerr
	}
	if err != nil {
		return err
	}
	return replaceFile(s.Temp, s.Path)
}

// update applies change to the data on disk and saves it. change returns false when nothing needs saving; then the
// data is read again, as it is. Returns the data, and an error when the file could not be read or written.
func (s *Store) update(change func(d *J) bool) (*J, error) {
	current, err := s.load() // an error if the file is damaged, so it is never overwritten
	if err != nil {
		return nil, err
	}
	if !change(current) {
		return s.load()
	}
	current.set("rev", jInt(current.get("rev").I+1))
	if err := s.write(current); err != nil {
		return nil, err
	}
	return current, nil
}

// replace puts imported data in place of everything, keeping the revision counter going.
func (s *Store) replace(imported *J) (*J, error) {
	return s.update(func(current *J) bool {
		keep := current.get("rev")
		current.Keys, current.Vals = append([]string(nil), imported.Keys...), append([]*J(nil), imported.Vals...)
		current.set("rev", keep)
		return true
	})
}
