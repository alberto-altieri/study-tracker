// The console look: the program that the keys drive (a port of the Python console edition, with the timing of the C
// one: it sleeps until the next moment the screen changes by itself).

package main

import (
	"errors"
	"fmt"
	"math"
	"os"
	"path/filepath"
	"strconv"
	"strings"
	"time"
)

var (
	tabKeys   = [5]string{"chrono", "planner", "stats", "sessions", "subjects"}
	tabNames  = [5]string{"Chronometer", "Planner", "Statistics", "Sessions", "Subjects"}
	shortTabs = [5]string{"Chrono", "Planner", "Stats", "Sessions", "Subjects"}
	ranges    = [4][2]string{{"7d", "7 days"}, {"30d", "30 days"}, {"12m", "12 months"}, {"all", "All time"}}
)

const minW, minH = 80, 24

// nowFunc is the clock, in seconds since 1970 (the test hook sets its own).
var nowFunc = func() float64 { return float64(time.Now().UnixNano()) / 1e9 }

type App struct {
	store                    *Store
	data                     *J
	model                    *Model
	stamp                    Stamp
	version                  int
	w, h, depth              int
	ascii                    bool
	th                       *Theme
	exportDir                string
	tab                      int
	pick, saved              string
	rng                      string
	statsSubject, logSubject string
	days                     int
	cursor                   map[string]int
	scroll                   [5]int
	follow                   bool
	modal                    Modal
	message                  string
	messageUntil             float64
	quit                     bool
	checked                  float64
	memoKeys                 map[string]string
	memoVals                 map[string]any
}

// newApp opens the data. An error means the file cannot be used (it is never overwritten then).
func newApp(path string, depth int, ascii bool, w, h int) (*App, error) {
	app := &App{store: newStore(path, func() float64 { return nowFunc() }), w: w, h: h, depth: depth, ascii: ascii,
		th: themeFor(depth), rng: "7d", days: 14, follow: true, cursor: map[string]int{"planner": 0, "sessions": 0, "subjects": 0},
		memoKeys: map[string]string{}, memoVals: map[string]any{}}
	app.exportDir = app.store.Dir
	d, err := app.store.load()
	if err != nil {
		return nil, err
	}
	app.setData(d)
	app.version = 0
	app.stamp = app.store.stamp()
	return app, nil
}

func (app *App) setData(d *J) {
	app.data, app.model = d, buildModel(d)
	app.version++
}

func (app *App) now() float64     { return nowFunc() }
func (app *App) today() Day       { return todayOf(app.now()) }
func (app *App) elapsed() float64 { return elapsed(app.model.Timer, app.now()) }

func (app *App) memo(name, key string, build func() any) any {
	if k, ok := app.memoKeys[name]; ok && k == key {
		return app.memoVals[name]
	}
	v := build()
	app.memoKeys[name], app.memoVals[name] = key, v
	return v
}

func (app *App) plan() *Plan {
	today := app.today()
	return app.memo("plan", fmt.Sprint(app.version, today), func() any {
		return makePlan(app.model.Subjects, app.model.Rows, today)
	}).(*Plan)
}

func (app *App) stats() *Stats {
	today, flt := app.today(), app.validFilter(app.statsSubject)
	return app.memo("stats", fmt.Sprint(app.version, today, app.rng, "\x00", flt), func() any {
		return buildStats(app.model.Rows, app.rng, flt, today)
	}).(*Stats)
}

func (app *App) summary() *Summary {
	today := app.today()
	return app.memo("summary", fmt.Sprint(app.version, today), func() any {
		return makeSummary(app.model.Rows, today)
	}).(*Summary)
}

func (app *App) nameOf(id string) string {
	if s := app.model.subject(id); s != nil {
		return clean(s.Name)
	}
	return "No subject"
}

func (app *App) subjectColour(id string) (int, bool) {
	if s := app.model.subject(id); s != nil {
		return s.Color, true
	}
	return 0, false
}

func (app *App) filterOptions() []string {
	options := []string{""}
	for _, s := range app.model.Subjects {
		options = append(options, s.ID)
	}
	for _, x := range app.model.Sessions {
		if x.SID == "" {
			return append(options, "none")
		}
	}
	return options
}

func indexOf(list []string, value string) int {
	for i, v := range list {
		if v == value {
			return i
		}
	}
	return -1
}

func (app *App) validFilter(value string) string {
	if indexOf(app.filterOptions(), value) >= 0 {
		return value
	}
	return ""
}

func (app *App) filterLabel(value string) string {
	switch value = app.validFilter(value); value {
	case "":
		return "All subjects"
	case "none":
		return "No subject"
	}
	return app.nameOf(value)
}

// ---- saving --------------------------------------------------------------------------------------------------

// osErrText: what went wrong with which file.
func osErrText(err error) string {
	var pe *os.PathError
	if errors.As(err, &pe) {
		return pe.Path + ": " + errText(pe.Err)
	}
	var le *os.LinkError
	if errors.As(err, &le) {
		return le.New + ": " + errText(le.Err)
	}
	return errText(err)
}

// change applies fn to what is saved right now, so nothing another window did is lost. fn returns false when there
// is nothing to save. Returns false when the file could not be read or written (a notice says why).
func (app *App) change(fn func(d *J) bool) bool {
	d, err := app.store.update(fn)
	var de *DataError
	if errors.As(err, &de) {
		app.notice("Not saved", "Your data file could not be read, so nothing was changed. "+de.Error())
		return false
	}
	if err != nil {
		app.notice("Not saved", "The data file could not be written: "+osErrText(err))
		return false
	}
	app.setData(d)
	app.stamp = app.store.stamp()
	return true
}

func (app *App) flash(text string, seconds float64) {
	app.message, app.messageUntil = text, app.now()+seconds
}

func (app *App) notice(title, text string) { app.modal = &Notice{title, text} }

// ---- the chronometer -----------------------------------------------------------------------------------------

func (app *App) goTab(tab int) {
	app.tab, app.saved, app.follow = tab, "", true
}

func (app *App) start(subjectID string) {
	if app.model.Timer != nil {
		app.flash("A session is already open. Stop or discard it first.", 4)
		return
	}
	started := false
	if app.change(func(d *J) bool {
		started = timerStart(d, subjectID, app.now())
		return started
	}) && started {
		app.pick, app.saved = subjectID, ""
		app.tab = 0
	}
}

func (app *App) toggle() {
	if app.model.Timer == nil {
		app.start(app.pick)
		return
	}
	app.change(func(d *J) bool { return timerToggle(d, app.now()) })
}

// finish stops the chronometer: seconds = 0 discards. With a firstStart, only the session that began then.
func (app *App) finish(seconds int64, firstStart *float64) {
	t := app.model.Timer
	if t == nil {
		return
	}
	if firstStart == nil {
		first := t.J.get("firstStart").num()
		firstStart = &first
	}
	subject, saved := t.SID, false
	ok := app.change(func(d *J) bool {
		saved = timerFinish(d, seconds, firstStart)
		return true // the file is written even when there was nothing left to stop, like the Python edition does
	})
	if ok && saved {
		app.saved = "Saved " + dur(float64(seconds)) + " to " + app.nameOf(subject) + "."
	} else {
		app.saved = ""
	}
}

func (app *App) stop() {
	t := app.model.Timer
	if t == nil {
		return
	}
	seconds := halfUp(app.elapsed())
	if seconds <= LongSession {
		app.finish(seconds, nil)
		return
	}
	first := t.J.get("firstStart").num()
	save := func(v map[string]string) string {
		minutes, ok := pyFloat(v["minutes"])
		if !ok || !(minutes > 0) {
			return "Enter the number of minutes you really studied."
		}
		app.finish(halfUp(minutes*60), &first)
		return ""
	}
	app.modal = &Form{title: "That was a long session", saveLabel: "Save", save: save,
		intro: "The chronometer shows " + dur(float64(seconds)) + ". How many minutes did you actually study?",
		fields: []*Field{newField("minutes", "Minutes", "number", strconv.FormatInt(halfUp(float64(seconds)/60.0), 10), nil,
			true, "A number, such as 90")}}
}

func (app *App) discard() {
	if app.model.Timer != nil {
		app.modal = newQuestion("Discard this time?", "Discard this time? It will not be saved.",
			func() { app.finish(0, nil) }, "Discard")
	}
}

func (app *App) chooseSubject(step int) {
	t := app.model.Timer
	options := []string{""}
	for _, s := range app.model.Subjects {
		options = append(options, s.ID)
	}
	current := app.pick
	if t != nil {
		current = t.SID
	}
	if indexOf(options, current) < 0 {
		current = ""
	}
	pick := options[floorMod(int64(indexOf(options, current)+step), int64(len(options)))]
	app.saved = ""
	if t != nil {
		app.change(func(d *J) bool {
			timer := d.get("timer")
			if !timer.isObj() {
				return false
			}
			if pick == "" {
				timer.set("subjectId", jNull())
			} else {
				timer.set("subjectId", jStr(pick))
			}
			return true
		})
	}
	app.pick = pick
}

// pyFloat is Python's float() for what a number field can hold (digits and points): huge numbers are infinite.
func pyFloat(text string) (float64, bool) {
	v, err := strconv.ParseFloat(text, 64)
	if err != nil && !errors.Is(err, strconv.ErrRange) {
		return 0, false
	}
	return v, text != "" && !strings.ContainsAny(text, "_xXpP")
}

// ---- subjects -----------------------------------------------------------------------------------------------

func (app *App) editSubject(s *Subject) {
	var count [8]int
	for _, x := range app.model.Subjects {
		count[floorMod(int64(x.Color), 8)]++
	}
	free := 0
	for c := 1; c < 8; c++ {
		if count[c] < count[free] {
			free = c
		}
	}
	name, hours, exam, difficulty, colour, ident := "", "", "", "2", strconv.Itoa(free), ""
	if s != nil {
		name, exam, colour, ident = s.Name, s.Exam, strconv.Itoa(s.Color), s.ID
		if s.Goal != 0 {
			hours = numText(s.Goal)
		}
		if s.Difficulty != 0 {
			difficulty = strconv.Itoa(s.Difficulty)
		}
	}
	colours := make([]choice, 8)
	for i := range colours {
		colours[i] = choice{strconv.Itoa(i), ColourNames[i]}
	}
	fields := []*Field{
		newField("name", "Name", "text", name, nil, true, ""),
		newField("hours", "Hours planned", "number", hours, nil, false, "In total for this subject. Leave empty if you have no plan."),
		newField("exam", "Exam date", "date", exam, nil, false, "YYYY-MM-DD. PgUp and PgDn change the day. Leave empty if unknown."),
		newField("difficulty", "How hard is it?", "choice", difficulty, []choice{{"1", "Easy"}, {"2", "Medium"}, {"3", "Hard"}}, false,
			"Left and Right choose."),
		newField("colour", "Colour", "colour", colour, colours, false, "Left and Right choose.")}
	save := func(v map[string]string) string {
		goal := 0.0
		if v["hours"] != "" {
			h, ok := pyFloat(v["hours"])
			if !ok {
				return "Hours planned must be a number."
			}
			if math.IsInf(h, 0) { // hundreds of digits: the file would say Infinity, which the web pages refuse
				return "Hours planned must be a smaller number."
			}
			goal = h
		}
		if v["exam"] != "" {
			if _, ok := parseDay(v["exam"]); !ok || !isDayText(v["exam"]) {
				return "Write the exam date as YYYY-MM-DD, for example 2027-01-14."
			}
		}
		colourIndex, _ := strconv.Atoi(v["colour"])
		level, _ := strconv.Atoi(v["difficulty"])
		apply := func(x *J) {
			x.set("name", jStr(v["name"]))
			x.set("color", jInt(int64(colourIndex)))
			if goal > 0 {
				x.set("goalHours", jFloat(goal))
			} else {
				x.set("goalHours", jNull())
			}
			if v["exam"] != "" {
				x.set("examDate", jStr(v["exam"]))
			} else {
				x.set("examDate", jNull())
			}
			x.set("difficulty", jInt(int64(level)))
		}
		found, made := false, ""
		ok := app.change(func(d *J) bool {
			if ident != "" {
				for _, x := range d.get("subjects").A {
					if x.get("id").text() == ident {
						apply(x)
						found = true
						return true
					}
				}
				return false
			}
			x := jObj()
			apply(x)
			made = uid()
			x.set("id", jStr(made))
			list := d.get("subjects")
			list.A = append(list.A, x)
			if timer := d.get("timer"); app.tab == 0 && timer.isObj() {
				timer.set("subjectId", jStr(made))
			}
			return true
		})
		if ident != "" && ok && !found { // (when it could not be saved, a notice says so already)
			app.notice("Subject not found", "This subject was deleted in another window.")
		} else if ident == "" && ok && app.tab == 0 {
			app.pick, app.saved = made, ""
		}
		return ""
	}
	title := "New subject"
	if s != nil {
		title = "Edit subject"
	}
	app.modal = &Form{title: title, fields: fields, save: save, saveLabel: "Save"}
}

func (app *App) deleteSubject(s *Subject) {
	n := 0
	for _, x := range app.model.Sessions {
		if x.SID == s.ID {
			n++
		}
	}
	text := "Delete \"" + clean(s.Name) + "\"?"
	if n > 0 {
		text += " Its " + plural(int64(n), "session") + " will stay in your history as \"No subject\"."
	}
	id := s.ID
	yes := func() {
		app.change(func(d *J) bool {
			list := d.get("subjects")
			var keep []*J
			for _, x := range list.A {
				if x.get("id").text() != id || !x.get("id").isStr() {
					keep = append(keep, x)
				}
			}
			list.A = keep
			for _, x := range d.get("sessions").A {
				if x.get("subjectId").isStr() && x.get("subjectId").S == id {
					x.set("subjectId", jNull())
				}
			}
			if t := d.get("timer"); t.isObj() && t.get("subjectId").isStr() && t.get("subjectId").S == id {
				t.set("subjectId", jNull())
			}
			return true
		})
		if app.pick == id {
			app.pick = ""
		}
	}
	app.modal = newQuestion("Delete subject", text, yes, "Delete")
}

// ---- sessions -----------------------------------------------------------------------------------------------

func (app *App) editSession(x *Session) {
	today := app.today()
	var start Local
	if x != nil {
		start = localDT(x.Start)
	} else {
		start = localDT(app.now() * 1000)
	}
	shownDate, shownTime := start.Day.iso(), pad2(int64(start.Hour))+":"+pad2(int64(start.Minute))
	subject, minutes, ident := app.validFilter(app.logSubject), "30", ""
	if subject == "none" {
		subject = ""
	}
	if x != nil {
		subject, ident = x.SID, x.ID
		two, _ := strconv.ParseFloat(strconv.FormatFloat(x.Seconds/60.0, 'f', 2, 64), 64) // round(seconds / 60, 2)
		minutes = numText(two)
	}
	options := []choice{{"", "No subject"}}
	for _, s := range app.model.Subjects {
		options = append(options, choice{s.ID, clean(s.Name)})
	}
	fields := []*Field{
		newField("subject", "Subject", "select", subject, options, false, "Left and Right choose."),
		newField("date", "Date", "date", shownDate, nil, true, "YYYY-MM-DD. PgUp and PgDn change the day."),
		newField("time", "Start time", "time", shownTime, nil, true, "HH:MM, 24 hours. PgUp and PgDn change it by 5 minutes."),
		newField("minutes", "Length in minutes", "number", minutes, nil, true, "A number, such as 45")}
	save := func(v map[string]string) string {
		day, ok := Day(0), false
		if isDayText(v["date"]) {
			day, ok = parseDay(v["date"])
		}
		clock := timeText.FindStringSubmatch(v["time"])
		if !ok {
			return "Write the date as YYYY-MM-DD."
		}
		if day > today {
			return "The date cannot be in the future."
		}
		if day < dayFromCivil(1970, 1, 2) { // an earlier start would be dropped on loading (and Windows cannot count it)
			return "The date must be 2 January 1970 or later."
		}
		hour, minute := 0, 0
		if clock != nil {
			hour, _ = strconv.Atoi(clock[1])
			minute, _ = strconv.Atoi(clock[2])
		}
		if clock == nil || hour > 23 || minute > 59 {
			return "Write the time as HH:MM, for example 18:30."
		}
		length, okLength := pyFloat(v["minutes"])
		if !okLength {
			length = 0
		}
		if length < 0.1 {
			return "The length must be at least 0.1 minutes."
		}
		startMS := localMS(day, hour, minute)
		seconds := halfUp(length * 60)
		unchanged := x != nil && v["date"] == shownDate && pad2(int64(hour))+":"+pad2(int64(minute)) == shownTime
		found := false
		ok = app.change(func(d *J) bool {
			subjectID := jNull()
			if v["subject"] != "" {
				subjectID = jStr(v["subject"])
			}
			if ident != "" {
				for _, s := range d.get("sessions").A {
					if s.get("id").text() == ident && s.get("id").isStr() {
						s.set("subjectId", subjectID)
						s.set("seconds", jInt(seconds))
						if !unchanged {
							s.set("start", jInt(startMS))
						} else {
							s.set("start", s.get("start"))
						}
						found = true
						return true
					}
				}
				return false
			}
			s := jObj()
			s.set("subjectId", subjectID)
			s.set("seconds", jInt(seconds))
			s.set("id", jStr(uid()))
			s.set("start", jInt(startMS))
			list := d.get("sessions")
			list.A = append(list.A, s)
			return true
		})
		if ident != "" && ok && !found { // (when it could not be saved, a notice says so already)
			app.notice("Session not found", "This session was deleted in another window.")
		}
		return ""
	}
	title := "Log a past session"
	if x != nil {
		title = "Edit session"
	}
	app.modal = &Form{title: title, fields: fields, save: save, saveLabel: "Save"}
}

func (app *App) deleteSession(x *Session) {
	id := x.ID
	app.modal = newQuestion("Delete session", "Delete this "+dur(x.Seconds)+" session?", func() {
		app.change(func(d *J) bool {
			list := d.get("sessions")
			var keep []*J
			for _, s := range list.A {
				if s.get("id").text() != id || !s.get("id").isStr() {
					keep = append(keep, s)
				}
			}
			list.A = keep
			return true
		})
	}, "Delete")
}

// ---- a backup file ------------------------------------------------------------------------------------------

func (app *App) export() {
	name := "study-log-" + app.today().iso() + ".json"
	def := filepath.Join(app.exportDir, name)
	write := func(path string) {
		if err := os.MkdirAll(filepath.Dir(path), 0o777); err != nil {
			app.notice("Not exported", "The file could not be written: "+osErrText(err))
			return
		}
		if err := os.WriteFile(path, []byte(dumpFile(app.data)), 0o666); err != nil {
			app.notice("Not exported", "The file could not be written: "+osErrText(err))
			return
		}
		app.flash("Exported to "+path, 8)
	}
	save := func(v map[string]string) string {
		path := typedPath(v["path"])
		if pyStrip(v["path"]) == "" {
			return "Type where to save the file."
		}
		if fi, err := os.Stat(path); err == nil && fi.IsDir() {
			return "That is a folder. Add a file name, for example " + name + "."
		}
		if _, err := os.Stat(path); err == nil {
			app.modal = newQuestion("Replace this file?", path+" already exists. Replace it?", func() { write(path) }, "Replace")
		} else {
			write(path)
		}
		return ""
	}
	app.modal = &Form{title: "Export a backup", saveLabel: "Export", save: save,
		intro:  "Saves everything (subjects, sessions and the chronometer) in one file.",
		fields: []*Field{newField("path", "File", "text", def, nil, true, "")}}
}

func (app *App) importFile() {
	replace := func(imported *J) {
		normalize(imported, app.now()*1000)
		d, err := app.store.replace(imported)
		if err != nil {
			var de *DataError
			if errors.As(err, &de) {
				app.notice("Not imported", de.Error())
			} else {
				app.notice("Not imported", osErrText(err))
			}
			return
		}
		app.setData(d)
		app.stamp, app.pick, app.saved = app.store.stamp(), "", ""
		app.flash("Imported. Everything was replaced.", 4)
	}
	save := func(v map[string]string) string {
		path := typedPath(v["path"])
		fi, err := os.Stat(path)
		if err != nil {
			return "That file is not a Study Log backup."
		}
		if fi.Size() > MaxFile {
			return "That file is too large to be a Study Log backup."
		}
		raw, err := os.ReadFile(path)
		if err != nil {
			return "That file is not a Study Log backup."
		}
		imported, err := parseJSON(string(raw))
		if err != nil || !imported.isObj() || !imported.get("subjects").isArr() || !imported.get("sessions").isArr() {
			return "That file is not a Study Log backup."
		}
		app.modal = newQuestion("Replace everything?", "Replace everything here with the contents of this file?",
			func() { replace(imported) }, "Replace")
		return ""
	}
	app.modal = &Form{title: "Import a backup", saveLabel: "Import", save: save,
		intro:  "Type or paste the path of a Study Log backup file. Everything here is replaced by it.",
		fields: []*Field{newField("path", "File", "text", "", nil, true, "")}}
}

// ---- keys ---------------------------------------------------------------------------------------------------

func (app *App) onKey(k string) {
	if k == "ctrl-c" {
		app.quit = true
		return
	}
	if app.modal != nil {
		modal := app.modal
		if modal.key(k) && app.modal == modal {
			app.modal = nil
		}
		return
	}
	switch k {
	case "q", "Q":
		app.quit = true
	case "?", "f1":
		app.modal = &Help{}
	case "1", "2", "3", "4", "5":
		app.goTab(int(k[0] - '1'))
	case "tab":
		app.goTab((app.tab + 1) % 5)
	case "btab":
		app.goTab((app.tab + 4) % 5)
	case "b", "B":
		app.export()
	case "i", "I":
		app.importFile()
	default:
		switch app.tab {
		case 0:
			app.keysChrono(k)
		case 1:
			app.keysPlanner(k)
		case 2:
			app.keysStats(k)
		case 3:
			app.keysSessions(k)
		default:
			app.keysSubjects(k)
		}
	}
}

func (app *App) keysChrono(k string) {
	switch k {
	case " ", "enter":
		app.toggle()
	case "s", "S":
		app.stop()
	case "d", "D":
		app.discard()
	case "left", "right":
		if len(app.model.Subjects) > 0 {
			if k == "left" {
				app.chooseSubject(-1)
			} else {
				app.chooseSubject(1)
			}
		}
	case "n", "N":
		app.editSubject(nil)
	}
}

func (app *App) move(name string, step, count int) {
	app.cursor[name] = max(0, min(count-1, app.cursor[name]+step))
	app.follow = true
}

func (app *App) pageScroll(k string) {
	page := max(1, app.h-6)
	switch k {
	case "pgdn":
		app.scroll[app.tab] += page
	case "pgup":
		app.scroll[app.tab] = max(0, app.scroll[app.tab]-page)
	case "home":
		app.scroll[app.tab] = 0
	case "end":
		app.scroll[app.tab] = 1000000
	}
	app.follow = false
}

func (app *App) keysPlanner(k string) {
	order := app.plan().order()
	cur := app.cursor["planner"]
	switch {
	case k == "up":
		app.move("planner", -1, len(order))
	case k == "down":
		app.move("planner", 1, len(order))
	case k == "pgup" || k == "pgdn" || k == "home" || k == "end":
		app.pageScroll(k)
	case k == "n" || k == "N":
		app.editSubject(nil)
	case len(order) > 0 && 0 <= cur && cur < len(order):
		o := order[cur]
		if k == "enter" && o.Status == "active" {
			app.start(o.S.ID)
		} else if k == "e" || k == "E" || k == "enter" {
			app.editSubject(o.S)
		}
	}
}

func (app *App) keysStats(k string) {
	switch k {
	case "left", "right":
		i := 0
		for j, r := range ranges {
			if r[0] == app.rng {
				i = j
			}
		}
		if k == "right" {
			i++
		} else {
			i--
		}
		app.rng = ranges[floorMod(int64(i), 4)][0]
	case "f", "F":
		options := app.filterOptions()
		step := 1
		if k == "F" {
			step = -1
		}
		i := indexOf(options, app.validFilter(app.statsSubject))
		app.statsSubject = options[floorMod(int64(i+step), int64(len(options)))]
	case "up", "down":
		step := 2
		if k == "up" {
			step = -2
		}
		app.scroll[2] = max(0, app.scroll[2]+step)
		app.follow = false
	case "pgup", "pgdn", "home", "end":
		app.pageScroll(k)
	}
}

func (app *App) keysSessions(k string) {
	flat, days := app.visibleSessions()
	cur := app.cursor["sessions"]
	switch {
	case k == "up" || k == "down":
		if k == "down" && cur >= len(flat)-1 && len(days) > app.days {
			app.days += 14
		}
		step := 1
		if k == "up" {
			step = -1
		}
		again, _ := app.visibleSessions()
		app.move("sessions", step, len(again))
	case k == "pgup":
		app.move("sessions", -8, len(flat))
	case k == "pgdn":
		app.move("sessions", 8, len(flat))
	case k == "home":
		app.move("sessions", -1000000, len(flat))
	case k == "end":
		app.move("sessions", 1000000, len(flat))
	case k == "a" || k == "A" || k == "n" || k == "N":
		app.editSession(nil)
	case k == "f" || k == "F":
		options := app.filterOptions()
		step := 1
		if k == "F" {
			step = -1
		}
		i := indexOf(options, app.validFilter(app.logSubject))
		app.logSubject = options[floorMod(int64(i+step), int64(len(options)))]
		app.days, app.cursor["sessions"], app.follow = 14, 0, true
	case k == "o" || k == "O":
		app.days += 14
	case len(flat) > 0 && 0 <= cur && cur < len(flat):
		x := flat[cur].S
		switch k {
		case "enter", "e", "E":
			app.editSession(x)
		case "del", "bs", "x", "X":
			app.deleteSession(x)
		}
	}
}

func (app *App) keysSubjects(k string) {
	subjects := app.model.Subjects
	cols := subjectCols(app.w - 2)
	cur := app.cursor["subjects"]
	switch {
	case k == "left":
		app.move("subjects", -1, len(subjects))
	case k == "right":
		app.move("subjects", 1, len(subjects))
	case k == "up":
		app.move("subjects", -cols, len(subjects))
	case k == "down":
		app.move("subjects", cols, len(subjects))
	case k == "home":
		app.move("subjects", -1000000, len(subjects))
	case k == "end":
		app.move("subjects", 1000000, len(subjects))
	case k == "pgup" || k == "pgdn":
		app.pageScroll(k)
	case k == "n" || k == "N":
		app.editSubject(nil)
	case len(subjects) > 0 && 0 <= cur && cur < len(subjects):
		s := subjects[cur]
		switch k {
		case "enter":
			app.start(s.ID)
		case "e", "E":
			app.editSubject(s)
		case "del", "bs", "x", "X":
			app.deleteSubject(s)
		}
	}
}

// ---- drawing ------------------------------------------------------------------------------------------------

func (app *App) footerKeys() [][2]string {
	switch app.tab {
	case 0:
		t := app.model.Timer
		verb := "Start"
		if t != nil && t.StartedAt != 0 {
			verb = "Pause"
		} else if t != nil {
			verb = "Resume"
		}
		keys := [][2]string{{"Space", verb}}
		if t != nil {
			keys = append(keys, [2]string{"S", "Stop and save"}, [2]string{"D", "Discard"})
		}
		return append(keys, [2]string{"← →", "Subject"}, [2]string{"N", "New subject"})
	case 1:
		return [][2]string{{"↑ ↓", "Choose"}, {"Enter", "Start"}, {"E", "Edit"}, {"N", "New subject"}}
	case 2:
		return [][2]string{{"← →", "Period"}, {"F", "Subject"}, {"↑ ↓", "Scroll"}}
	case 3:
		return [][2]string{{"↑ ↓", "Choose"}, {"Enter", "Edit"}, {"Del", "Delete"}, {"A", "Add"}, {"F", "Subject"}, {"O", "Older"}}
	}
	return [][2]string{{"Arrows", "Choose"}, {"Enter", "Start"}, {"E", "Edit"}, {"Del", "Delete"}, {"N", "New"}}
}

func (app *App) drawHeader(cv *Canvas) {
	th, w := app.th, cv.W
	cv.PutA(1, 0, "STUDY LOG", th.Accent, Bold)
	x := 12
	for i := range tabKeys {
		name := shortTabs[i]
		if w >= 100 {
			name = tabNames[i]
		}
		label := strconv.Itoa(i+1) + " " + name
		tabLabel(cv, x, 0, label, i == app.tab, th)
		x += len(label) + 3
	}
	now := localNow(app.now())
	_, m, d := now.Day.civil()
	type part struct {
		text   string
		colour int32
	}
	parts := []part{{Weekdays[now.Day.weekday()][:3] + " " + strconv.Itoa(d) + " " + Months[m-1][:3] + "  " +
		pad2(int64(now.Hour)) + ":" + pad2(int64(now.Minute)), th.Soft}}
	if t := app.model.Timer; t != nil {
		if t.StartedAt != 0 {
			parts = append([]part{{"● " + clockText(app.elapsed()), th.Chart}}, parts...)
		} else {
			parts = append([]part{{"○ " + clockText(app.elapsed()) + " paused", th.Accent}}, parts...)
		}
	}
	right := w - 1
	for i := len(parts) - 1; i >= 0; i-- {
		p := parts[i]
		if right-textWidth(p.text)-1 > x {
			right -= textWidth(p.text)
			var attrs uint8
			if p.colour != th.Soft {
				attrs = Bold
			}
			cv.PutA(right, 0, p.text, p.colour, attrs)
			right -= 3
		}
	}
}

func (app *App) drawFooter(cv *Canvas) {
	th, w, y := app.th, cv.W, cv.H-1
	if app.message != "" && app.now() < app.messageUntil {
		cv.PutA(1, y, clip(app.message, w-2), th.Text, Bold)
		return
	}
	right := [][2]string{{"?", "Help"}, {"B", "Backup"}, {"Q", "Quit"}}
	rw := 0
	for _, r := range right {
		rw += len(r[0]) + len(r[1]) + 3
	}
	x := w - 1 - rw
	for _, r := range right {
		cv.PutA(x, y, r[0], th.Accent, Bold)
		cv.Put(x+len(r[0])+1, y, r[1], th.Soft)
		x += len(r[0]) + len(r[1]) + 3
	}
	x = 1
	for _, k := range app.footerKeys() {
		width := textWidth(k[0]) + len(k[1]) + 3
		if x+width > w-rw-2 {
			break
		}
		cv.PutA(x, y, k[0], th.Accent, Bold)
		cv.Put(x+textWidth(k[0])+1, y, k[1], th.Soft)
		x += width
	}
}

// draw is the whole screen.
func (app *App) draw() *Canvas {
	w, h, th := app.w, app.h, app.th
	cv := newCanvas(w, h, th.Text, th.Bg, false)
	if w < minW || h < minH {
		lines := []string{"Study Log needs a larger window.", fmt.Sprintf("It is %d x %d now; it needs at least %d x %d.", w, h, minW, minH),
			"Make this window bigger (or use a smaller font)."}
		for i, line := range lines {
			colour, attrs := th.Soft, uint8(0)
			if i == 0 {
				colour, attrs = th.Text, Bold
			}
			cv.PutA(max(0, fd(w-len(line), 2)), max(0, fd(h, 2)-1+i), clip(line, w), colour, attrs)
		}
		return cv
	}
	app.drawHeader(cv)
	app.drawFooter(cv)
	pad := 0
	if h >= 30 {
		pad = 1
	}
	vx, vy, vw, vh := 1, 1+pad, w-2, h-2-pad
	var page Page
	switch app.tab {
	case 0:
		page = app.viewChrono(vw, vh)
	case 1:
		page = app.viewPlanner(vw, vh)
	case 2:
		page = app.viewStats(vw, vh)
	case 3:
		page = app.viewSessions(vw, vh)
	default:
		page = app.viewSubjects(vw, vh)
	}
	content := page.cv
	top := app.scroll[app.tab]
	if content.H <= vh {
		top = 0
	} else {
		if app.follow && page.focus != nil {
			a, b, margin, to := page.focus[0], page.focus[1], 0, 0
			if a > 3 {
				margin, to = 2, a-2
			}
			if a < top+margin {
				top = max(0, to)
			}
			if b > top+vh {
				top = b - vh
			}
		}
		top = max(0, min(top, content.H-vh))
	}
	app.scroll[app.tab] = top
	cv.Blit(content, vx, vy, 0, top, vw, vh)
	if content.H > vh {
		thumb := max(1, vh*vh/content.H)
		where := top * (vh - thumb) / max(1, content.H-vh)
		for i := 0; i < vh; i++ {
			if where <= i && i < where+thumb {
				cv.Put(w-1, vy+i, full, th.Soft)
			} else {
				cv.Put(w-1, vy+i, "░", th.Faint)
			}
		}
	}
	if app.modal != nil {
		cv.DimAll(0.55) // the page stays visible behind the dialog, but faint
		app.modal.draw(cv, th)
	}
	return cv
}

// ---- the loop -----------------------------------------------------------------------------------------------

// signature is what the screen shows that changes by itself as time passes. The seconds on the chronometer change
// when the chronometer says so, which is not at the turn of a clock second: the screen must follow that moment.
type signature struct {
	second, minute int64
	today          Day
	message        bool
}

func (app *App) signature() signature {
	now := app.now()
	s := signature{minute: int64(math.Floor(now / 60)), today: todayOf(now), message: app.message != "" && now < app.messageUntil}
	if app.model.Timer != nil {
		s.second = wholeSeconds(app.elapsed())
	}
	return s
}

// waitTime is how long to sleep until something on the screen changes by itself: the next second of a running
// chronometer, the next minute, the end of a message. At most a second, to look at the disk and the clock.
func (app *App) waitTime() time.Duration {
	now, best := app.now(), 1.0
	if t := app.model.Timer; t != nil && t.StartedAt != 0 {
		e := app.elapsed()
		best = math.Min(best, math.Floor(e)+1-e)
	}
	best = math.Min(best, 60-(now-60*math.Floor(now/60)))
	if app.message != "" && app.messageUntil > now {
		best = math.Min(best, app.messageUntil-now)
	}
	ms := int(best*1000) + 2 // a little after the moment, never before it
	return time.Duration(max(1, ms)) * time.Millisecond
}

func (app *App) windowTitle() string {
	t := app.model.Timer
	if t == nil {
		return "Study Log"
	}
	if t.StartedAt != 0 {
		return clockText(app.elapsed()) + " - Study Log"
	}
	return "Paused " + clockText(app.elapsed()) + " - Study Log"
}

// checkDisk picks up changes made by another window or edition.
func (app *App) checkDisk() bool {
	if app.modal != nil {
		return false
	}
	stamp := app.store.stamp()
	if stamp == app.stamp {
		return false
	}
	d, err := app.store.load()
	app.stamp = stamp
	if err != nil {
		app.flash("The data file cannot be read: "+err.Error(), 10)
		return true
	}
	app.setData(d)
	return true
}

// run is the loop of the console look: draw when something changed, then wait for keys until the next change.
func (app *App) run(term *Terminal) {
	screen := &Screen{colours: newColours(app.depth), ascii: app.ascii}
	var shown signature
	title, dirty := "", true
	for !app.quit {
		if w, h := term.size(); w != app.w || h != app.h {
			app.w, app.h = w, h
			screen.forget()
			dirty = true
		}
		if real := nowFunc(); real-app.checked > 1 {
			app.checked = real
			if app.checkDisk() {
				dirty = true
			}
		}
		if s := app.signature(); dirty || s != shown {
			shown = s
			if out := screen.draw(app.draw()); out != "" {
				term.write(out)
			}
			if text := app.windowTitle(); text != title {
				title = text
				term.title(text)
			}
			dirty = false
		}
		keys, stop := term.keys(app.waitTime())
		for _, k := range keys {
			app.onKey(k)
			dirty = true
			if app.quit {
				break
			}
		}
		if stop {
			return
		}
	}
}
