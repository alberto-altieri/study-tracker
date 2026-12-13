// The two web looks: a small server on this computer for the page of the Minimal or the Vista look (the same pages
// as the Python editions, and the same answers, so the pages cannot tell the difference).

package main

import (
	"embed"
	"errors"
	"fmt"
	"io"
	"math"
	"net"
	"net/http"
	"os"
	"os/exec"
	"os/signal"
	"runtime"
	"strconv"
	"strings"
	"sync"
	"time"
)

//go:embed pages/minimal.html pages/vista.html
var pageFiles embed.FS

// The page is not allowed to contact anything except this program.
const pagePolicy = "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; connect-src 'self'; " +
	"img-src data:; frame-ancestors 'none'"

func pageText(look string) string {
	raw, _ := pageFiles.ReadFile("pages/" + look + ".html")
	return string(raw)
}

// errConflict: the data was changed by another tab or window since the page read it.
var errConflict = errors.New("changed elsewhere")

type badData string // the page sent something that cannot be saved

func (e badData) Error() string { return string(e) }

type server struct {
	store *Store
	look  string // minimal or vista: the page at /
	mu    sync.Mutex
	port  int
}

// load reads the file as it is (the page tidies it). A damaged file is badData, a file that cannot be read an OS error.
func (s *server) load() (*J, error) {
	raw, err := os.ReadFile(s.store.Path)
	if errors.Is(err, os.ErrNotExist) {
		return blankRaw(), nil
	}
	if err != nil {
		return nil, err
	}
	d, err := parseJSON(string(raw))
	if err != nil {
		return nil, badData(err.Error())
	}
	if err := checkShape(d); err != nil {
		return nil, err
	}
	return d, nil
}

func checkShape(d *J) error {
	rev := d.get("rev")
	if !d.isObj() || rev == nil || rev.K != JInt || !d.get("subjects").isArr() || !d.get("sessions").isArr() {
		return badData("not a Study Log data file")
	}
	return nil
}

// save keeps what the page sent, if the page knew the latest data. Returns the new revision.
func (s *server) save(d *J) (int64, error) {
	if err := checkShape(d); err != nil {
		return 0, err
	}
	if v := d.get("version"); !v.isNum() || v.num() != Version {
		// a tab still open from an older version would drop what it does not know about
		return 0, badData("this page is from an older version: reload it")
	}
	s.mu.Lock()
	defer s.mu.Unlock()
	current, err := s.load() // an error when the file is damaged, so it is never overwritten
	if err != nil {
		return 0, err
	}
	if d.get("rev").I != current.get("rev").I {
		return 0, errConflict
	}
	d.set("rev", jInt(d.get("rev").I+1))
	if err := s.store.write(d); err != nil {
		return 0, err
	}
	return d.get("rev").I, nil
}

// finiteCopy: NaN and the infinities become null, since JSON (and so the page) has no words for them.
func finiteCopy(j *J) *J {
	switch j.K {
	case JFloat:
		if math.IsNaN(j.F) || math.IsInf(j.F, 0) {
			return jNull()
		}
	case JArr:
		out := &J{K: JArr, A: make([]*J, len(j.A))}
		for i, v := range j.A {
			out.A[i] = finiteCopy(v)
		}
		return out
	case JObj:
		out := &J{K: JObj, Keys: j.Keys, Vals: make([]*J, len(j.Vals))}
		for i, v := range j.Vals {
			out.Vals[i] = finiteCopy(v)
		}
		return out
	}
	return j
}

func (s *server) reply(w http.ResponseWriter, status int, body []byte, kind string) {
	h := w.Header()
	h.Set("Content-Type", kind)
	h.Set("Content-Length", strconv.Itoa(len(body)))
	h.Set("Cache-Control", "no-store")
	h.Set("X-Content-Type-Options", "nosniff")
	w.WriteHeader(status)
	w.Write(body)
}

func (s *server) json(w http.ResponseWriter, status int, value *J) {
	s.reply(w, status, []byte(dumpCompact(value)), "application/json; charset=utf-8")
}

func object(pairs ...any) *J {
	o := jObj()
	for i := 0; i < len(pairs); i += 2 {
		switch v := pairs[i+1].(type) {
		case string:
			o.set(pairs[i].(string), jStr(v))
		case int64:
			o.set(pairs[i].(string), jInt(v))
		}
	}
	return o
}

// local: only pages of this program may use it, not other websites open in the same browser.
func (s *server) local(r *http.Request) bool {
	hosts := []string{"127.0.0.1:" + strconv.Itoa(s.port), "localhost:" + strconv.Itoa(s.port)}
	origin, sent := r.Header["Origin"]
	host := r.Host
	okHost, okOrigin := false, !sent
	for _, h := range hosts {
		okHost = okHost || host == h
		okOrigin = okOrigin || (len(origin) > 0 && origin[0] == "http://"+h)
	}
	return okHost && okOrigin
}

// page is the page of a look, already in the saved colour theme so that it never flashes the other one.
func (s *server) page(look string) []byte {
	text := pageText(look)
	s.mu.Lock()
	d, err := s.load()
	s.mu.Unlock()
	if err == nil {
		if theme := d.get("theme").text(); theme == "light" || theme == "dark" {
			text = strings.Replace(text, `<html lang="en">`, `<html lang="en" data-theme="`+theme+`">`, 1)
		}
	}
	return []byte(text)
}

func (s *server) ServeHTTP(w http.ResponseWriter, r *http.Request) {
	path := r.RequestURI // as sent: a query or a full address is not one of the paths below
	if r.Method == http.MethodGet || r.Method == http.MethodHead {
		if !s.local(r) {
			s.json(w, 403, object("error", "forbidden"))
			return
		}
		switch path {
		case "/", "/minimal", "/vista": // the look chosen at the start, and each look by its name
			look := s.look
			if path != "/" {
				look = path[1:]
			}
			w.Header().Set("Content-Security-Policy", pagePolicy)
			s.reply(w, 200, s.page(look), "text/html; charset=utf-8")
		case "/api/ping": // (looks: this program also serves the other look; the Python editions do not say that)
			ping := object("app", "study-log", "version", int64(Version), "design", s.look, "data", s.store.Path)
			ping.set("looks", jArr(jStr("minimal"), jStr("vista")))
			s.json(w, 200, ping)
		case "/api/data":
			s.mu.Lock() // (not while a save replaces the file: Windows would refuse the save)
			d, err := s.load()
			s.mu.Unlock()
			if err != nil {
				text := err.Error()
				if _, damaged := err.(badData); !damaged {
					text = osErrText(err)
				}
				s.json(w, 500, object("error", text+" ("+s.store.Path+")"))
				return
			}
			s.json(w, 200, finiteCopy(d))
		default:
			s.json(w, 404, object("error", "not found"))
		}
		return
	}
	if r.Method != http.MethodPost {
		s.json(w, 404, object("error", "not found"))
		return
	}
	if !s.local(r) || r.Header.Get("Content-Type") != "application/json" {
		s.json(w, 403, object("error", "forbidden"))
		return
	}
	if path != "/api/data" {
		s.json(w, 404, object("error", "not found"))
		return
	}
	if r.ContentLength <= 0 || r.ContentLength > MaxFile {
		s.json(w, 400, object("error", "the data is empty or too large"))
		return
	}
	raw, err := io.ReadAll(io.LimitReader(r.Body, r.ContentLength))
	if err != nil {
		s.json(w, 400, object("error", "the data did not arrive whole"))
		return
	}
	d, err := parseJSON(string(raw))
	if err != nil {
		s.json(w, 400, object("error", err.Error()))
		return
	}
	rev, err := s.save(d)
	var bad badData
	switch {
	case err == nil:
		s.json(w, 200, object("rev", rev))
	case errors.Is(err, errConflict):
		s.json(w, 409, object("error", "changed elsewhere"))
	case errors.As(err, &bad):
		s.json(w, 400, object("error", bad.Error()))
	default:
		s.json(w, 500, object("error", osErrText(err)))
	}
}

// openBrowser shows the page in the usual browser of this computer (nothing happens where there is none).
func openBrowser(url string) {
	var cmd *exec.Cmd
	switch {
	case os.Getenv("BROWSER") != "":
		cmd = exec.Command(strings.Fields(os.Getenv("BROWSER"))[0], url)
	case runtime.GOOS == "windows":
		cmd = exec.Command("rundll32", "url.dll,FileProtocolHandler", url)
	case runtime.GOOS == "darwin":
		cmd = exec.Command("open", url)
	case os.Getenv("DISPLAY") != "" || os.Getenv("WAYLAND_DISPLAY") != "":
		for _, name := range []string{"xdg-open", "x-www-browser", "sensible-browser", "firefox", "chromium", "google-chrome"} {
			if path, err := exec.LookPath(name); err == nil {
				cmd = exec.Command(path, url)
				break
			}
		}
	}
	if cmd != nil {
		cmd.Stdout, cmd.Stderr = nil, nil
		if cmd.Start() == nil {
			go cmd.Wait()
		}
	}
}

// runWeb serves the page of a web look until Ctrl+C. port is the first port to try (the next nine are tried too).
func runWeb(path, look string, port int, browser bool) {
	s := &server{store: newStore(path, nowFunc), look: look}
	var listener net.Listener
	for p := port; p < min(port+10, 65536); p++ {
		l, err := net.Listen("tcp", "127.0.0.1:"+strconv.Itoa(p))
		if err == nil {
			listener, s.port = l, p
			break
		}
		other, ok := askPingWait(p)
		if !ok || other.Data != path {
			continue // something else is there: try the next port
		}
		theirs := other.Design
		if theirs == "" {
			theirs = "minimal" // copies from before the Vista edition are minimal
		}
		url := fmt.Sprintf("http://127.0.0.1:%d/", p)
		if theirs != look && other.serves(look) { // this program, with the other look: it has this one too
			url += look
		} else if theirs != look {
			stopWith("The " + capitalized(theirs) + " edition of Study Log is already running on this data. Close its window " +
				"(or press Ctrl+C in it), then start this one again.")
		}
		if v, ok := other.Version.(float64); !ok || v != Version {
			stopWith("An older copy of Study Log is still running. Close its window (or press Ctrl+C in it), then start this one again.")
		}
		fmt.Println("Study Log is already running at " + url)
		if browser {
			openBrowser(url)
		}
		return
	}
	if listener == nil {
		stopWith("No free port found. Try: " + programName() + " --look " + look + " --port 9000")
	}
	url := fmt.Sprintf("http://127.0.0.1:%d/", s.port)
	other := map[string]string{"minimal": "vista", "vista": "minimal"}[look]
	fmt.Println("Study Log is running at " + url)
	fmt.Println("The " + capitalized(other) + " look is at " + url + other)
	fmt.Println("Your data is saved in " + path)
	fmt.Println("Keep this window open while you use it. Press Ctrl+C to stop.")
	if browser {
		time.AfterFunc(300*time.Millisecond, func() { openBrowser(url) })
	}
	stop := make(chan os.Signal, 1)
	signal.Notify(stop, os.Interrupt)
	go func() {
		<-stop
		fmt.Println("\nStopped.")
		os.Exit(0)
	}()
	srv := &http.Server{Handler: s, ReadHeaderTimeout: 10 * time.Second}
	if err := srv.Serve(listener); err != nil {
		stopWith("The server stopped: " + err.Error())
	}
}

// askPingWait asks a busy port whether a Study Log is there (with a second to answer, like the Python editions).
func askPingWait(port int) (ping, bool) {
	saved := direct.Timeout
	direct.Timeout = time.Second
	defer func() { direct.Timeout = saved }()
	return askPing(port)
}
