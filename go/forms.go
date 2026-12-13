// The dialogs of the console look: forms, questions, notices and the help.

package main

import (
	"regexp"
	"strconv"
	"strings"
	"unicode/utf8"
)

// Modal is a dialog: it takes the keys while it is open. key returns true when the dialog should close.
type Modal interface {
	key(k string) bool
	draw(cv *Canvas, th *Theme)
	kind() int // 1 form, 2 question, 3 notice, 4 help (what the test hook reports)
}

// option is one answer at the bottom of a dialog, such as "Y Replace". The one Enter would pick has an arrow.
func option(cv *Canvas, x, y int, key, name string, focused bool, th *Theme) int {
	mark, colour, attrs := " ", th.Soft, uint8(0)
	if focused {
		mark, colour, attrs = "►", th.Text, Bold
	}
	cv.PutA(x, y, mark, th.Accent, Bold)
	cv.PutA(x+2, y, key, th.Accent, Bold)
	cv.PutA(x+3+textWidth(key), y, name, colour, attrs)
	return 3 + textWidth(key) + textWidth(name)
}

// pyRange turns Python's slice [a:b] of a sequence of n items into Go bounds.
func pyRange(n, a, b int) (int, int) {
	fix := func(i int) int {
		if i < 0 {
			i += n
		}
		return max(0, min(i, n))
	}
	a, b = fix(a), fix(b)
	return a, max(a, b)
}

// ---- one line of a form -----------------------------------------------------------------------------------------

type choice struct{ value, name string }

// Field is one line of a form. kind: text, number, date, time (typed in), or select, choice, colour (picked).
type Field struct {
	name, label, kind, hint string
	required                bool
	options                 []choice
	text                    []rune // what was typed; pos counts characters, like a Python string
	pos, index              int
}

func newField(name, label, kind, value string, options []choice, required bool, hint string) *Field {
	f := &Field{name: name, label: label, kind: kind, hint: hint, required: required, options: options, text: []rune(value)}
	f.pos = len(f.text)
	for i, o := range options {
		if o.value == value {
			f.index = i
		}
	}
	return f
}

func (f *Field) picked() bool { return f.kind == "select" || f.kind == "choice" || f.kind == "colour" }

func (f *Field) value() string {
	if f.picked() && len(f.options) > 0 {
		return f.options[f.index].value
	}
	return pyStrip(string(f.text))
}

var (
	dateText = regexp.MustCompile(`^\d{4}-\d{2}-\d{2}$`)
	timeText = regexp.MustCompile(`^(\d{1,2}):(\d{2})$`)
)

// shift: PgUp and PgDn change a date by a day and a time by five minutes.
func (f *Field) shift(step int) {
	text := pyStrip(string(f.text))
	if f.kind == "date" {
		day, ok := Day(0), false
		if dateText.MatchString(text) {
			day, ok = parseDay(string(f.text))
		}
		if !ok {
			day = todayOf(nowFunc()) // (the clock of the program: the tests set their own)
		}
		f.text = []rune((day + Day(step)).iso())
	} else if f.kind == "time" {
		minutes := 5 * step
		if m := timeText.FindStringSubmatch(text); m != nil {
			h, _ := strconv.Atoi(m[1])
			mm, _ := strconv.Atoi(m[2])
			minutes += h*60 + mm
		}
		f.text = []rune(pad2(floorMod(floorDiv(int64(minutes), 60), 24)) + ":" + pad2(floorMod(int64(minutes), 60)))
	}
	f.pos = len(f.text)
}

// key handles a key; it returns true when the field used it.
func (f *Field) key(k string) bool {
	if f.picked() {
		switch k {
		case "left":
			f.index = int(floorMod(int64(f.index-1), int64(len(f.options))))
		case "right", " ":
			f.index = int(floorMod(int64(f.index+1), int64(len(f.options))))
		default:
			return false
		}
		return true
	}
	switch {
	case k == "left":
		f.pos = max(0, f.pos-1)
	case k == "right":
		f.pos = min(len(f.text), f.pos+1)
	case k == "home" || k == "ctrl-a":
		f.pos = 0
	case k == "end" || k == "ctrl-e":
		f.pos = len(f.text)
	case k == "bs":
		if f.pos > 0 {
			f.text = append(f.text[:f.pos-1:f.pos-1], f.text[f.pos:]...)
			f.pos--
		}
	case k == "del":
		if f.pos < len(f.text) {
			f.text = append(f.text[:f.pos:f.pos], f.text[f.pos+1:]...)
		}
	case k == "ctrl-u":
		f.text, f.pos = append([]rune{}, f.text[f.pos:]...), 0
	case k == "ctrl-k":
		f.text = f.text[:f.pos:f.pos]
	case (k == "pgup" || k == "pgdn") && (f.kind == "date" || f.kind == "time"):
		if k == "pgup" {
			f.shift(1)
		} else {
			f.shift(-1)
		}
	case utf8.RuneCountInString(k) == 1 && k >= " " && k != "\x7f":
		r, _ := utf8.DecodeRuneInString(k)
		if f.kind == "number" && r == ',' {
			r = '.'
		}
		allowed := map[string]string{"number": "0123456789.", "date": "0123456789-", "time": "0123456789:"}[f.kind]
		if allowed != "" && !strings.ContainsRune(allowed, r) {
			return true
		}
		text := make([]rune, 0, len(f.text)+1)
		text = append(append(append(text, f.text[:f.pos]...), r), f.text[f.pos:]...)
		f.text, f.pos = text, f.pos+1
	default:
		return false
	}
	return true
}

// ---- a form: fields with Save and Cancel ------------------------------------------------------------------------

// Form is a dialog with fields and Save / Cancel. save returns "" when it is done, or a message to show.
type Form struct {
	title, intro, saveLabel string
	fields                  []*Field
	save                    func(v map[string]string) string
	focus                   int
	err                     string
}

func (f *Form) kind() int  { return 1 }
func (f *Form) count() int { return len(f.fields) + 2 }

func (f *Form) submit() bool {
	values := map[string]string{}
	for i, fl := range f.fields {
		values[fl.name] = fl.value()
		if fl.required && values[fl.name] == "" {
			f.err = fl.label + " is required."
			f.focus = i
			return false
		}
	}
	if problem := f.save(values); problem != "" {
		f.err = problem
		return false
	}
	return true
}

func (f *Form) key(k string) bool {
	n := len(f.fields)
	if k == "esc" {
		return true
	}
	if k == "ctrl-s" {
		return f.submit()
	}
	if f.focus < n && f.fields[f.focus].key(k) {
		f.err = ""
		return false
	}
	switch {
	case k == "tab" || k == "down":
		f.focus = int(floorMod(int64(f.focus+1), int64(f.count())))
	case k == "btab" || k == "up":
		f.focus = int(floorMod(int64(f.focus-1), int64(f.count())))
	case k == "enter":
		if f.focus < n-1 {
			f.focus++
		} else if f.focus == n+1 {
			return true
		} else {
			return f.submit()
		}
	case (k == "left" || k == "right") && f.focus >= n:
		if f.focus == n {
			f.focus = n + 1
		} else {
			f.focus = n
		}
	}
	return false
}

func (f *Form) size(w int) (int, int, []string) {
	dw := min(w-4, 66)
	var lines []string
	if f.intro != "" {
		lines = wrap(f.intro, dw-6)
	}
	top := 1
	if len(lines) > 0 {
		top = len(lines) + 1
	}
	return dw, 2 + top + len(f.fields) + 4, lines
}

func (f *Form) draw(cv *Canvas, th *Theme) {
	w, h := cv.W, cv.H
	dw, dh, lines := f.size(w)
	x, y := fd(w-dw, 2), max(0, fd(h-dh, 2))
	panel(cv, x, y, dw, dh, th, f.title, th.Accent, true)
	row := y + 1
	for _, line := range lines {
		cv.Put(x+3, row, line, th.Text)
		row++
	}
	row++
	labelW := 0
	for _, fl := range f.fields {
		labelW = max(labelW, utf8.RuneCountInString(fl.label))
	}
	labelW += 2
	fieldW := dw - 6 - labelW
	for i, fl := range f.fields {
		focused := f.focus == i
		colour, attrs := th.Soft, uint8(0)
		if focused {
			colour, attrs = th.Text, Bold
		}
		cv.PutA(x+3, row+i, fl.label, colour, attrs)
		fx := x + 3 + labelW
		if fl.picked() {
			f.drawPicker(cv, th, fl, fx, row+i, fieldW, focused)
			continue
		}
		start := max(0, fl.pos-fieldW+1)
		a, b := pyRange(len(fl.text), start, start+fieldW)
		shown := string(fl.text[a:b])
		if focused {
			cv.PutBA(fx, row+i, strings.Repeat(" ", max(0, fieldW)), th.Text, th.Sel, 0)
			cv.PutBA(fx, row+i, shown, th.Text, th.Sel, 0)
			cv.Recolour(fx+fl.pos-start, row+i, 1, 1, NC, NC, int(Rev))
		} else {
			cv.Put(fx, row+i, strings.Repeat("_", max(0, fieldW)), th.Faint)
			cv.Put(fx, row+i, shown, th.Text)
		}
	}
	row += len(f.fields) + 1
	hint := ""
	if f.focus < len(f.fields) {
		hint = f.fields[f.focus].hint
	}
	cv.Put(x+3, row, clip(hint, dw-6), th.Soft)
	cv.PutA(x+3, row+1, clip(f.err, dw-6), th.Hot, Bold)
	bx := x + 3
	for j, o := range [][2]string{{"Ctrl+S", f.saveLabel}, {"Esc", "Cancel"}} {
		bx += option(cv, bx, y+dh-2, o[0], o[1], f.focus == len(f.fields)+j, th) + 4
	}
}

func (f *Form) drawPicker(cv *Canvas, th *Theme, fl *Field, x, y, w int, focused bool) {
	switch fl.kind {
	case "choice":
		for i, o := range fl.options {
			mark, colour, attrs := "○", th.Soft, uint8(0)
			if i == fl.index {
				mark, colour, attrs = "●", th.Text, Bold
			}
			cv.PutA(x, y, mark+" "+o.name, colour, attrs)
			x += utf8.RuneCountInString(o.name) + 5
		}
	case "colour":
		for i := range fl.options {
			swatch := th.subject(i, true)
			if i == fl.index {
				cv.PutA(x, y, "[", th.Text, Bold)
				cv.Put(x+1, y, "■", swatch)
				cv.PutA(x+2, y, "]", th.Text, Bold)
			} else {
				cv.Put(x+1, y, "■", swatch)
			}
			x += 3
		}
		cv.Put(x+1, y, fl.options[fl.index].name, th.Text)
	default:
		text := "◄ " + clip(fl.options[fl.index].name, w-4) + " ►"
		bg, attrs := int32(NC), uint8(0)
		if focused {
			bg, attrs = th.Sel, Bold
		}
		cv.PutBA(x, y, text, th.Text, bg, attrs)
	}
}

// ---- a question, a notice and the help ---------------------------------------------------------------------------

// Question is a yes or no question. The safe answer (No) is the one Enter gives.
type Question struct {
	title, text, yesLabel, noLabel string
	onYes                          func()
	focus                          int
}

func newQuestion(title, text string, onYes func(), yesLabel string) *Question {
	return &Question{title: title, text: text, onYes: onYes, yesLabel: yesLabel, noLabel: "Cancel", focus: 1}
}

func (q *Question) kind() int { return 2 }

func (q *Question) key(k string) bool {
	switch k {
	case "y", "Y":
		q.onYes()
		return true
	case "n", "N", "esc":
		return true
	case "left", "right", "tab", "btab", "up", "down":
		q.focus = 1 - q.focus
	case "enter", " ":
		if q.focus == 0 {
			q.onYes()
		}
		return true
	}
	return false
}

// messageBox: the frame and text of a question or a notice. Returns where it is and how tall.
func messageBox(cv *Canvas, th *Theme, title, text string) (int, int, int) {
	dw := min(cv.W-4, 60)
	lines := wrap(text, dw-6)
	dh := len(lines) + 6
	x, y := fd(cv.W-dw, 2), max(0, fd(cv.H-dh, 2))
	panel(cv, x, y, dw, dh, th, title, th.Accent, true)
	for i, line := range lines {
		cv.Put(x+3, y+2+i, line, th.Text)
	}
	return x, y, dh
}

func (q *Question) draw(cv *Canvas, th *Theme) {
	x, y, dh := messageBox(cv, th, q.title, q.text)
	bx := x + 3
	for j, o := range [][2]string{{"Y", q.yesLabel}, {"N", q.noLabel}} {
		bx += option(cv, bx, y+dh-2, o[0], o[1], q.focus == j, th) + 4
	}
}

type Notice struct{ title, text string }

func (n *Notice) kind() int { return 3 }

func (n *Notice) key(k string) bool { return k == "enter" || k == "esc" || k == " " || k == "q" }

func (n *Notice) draw(cv *Canvas, th *Theme) {
	x, y, dh := messageBox(cv, th, n.title, n.text)
	press(cv, x+3, y+dh-2, "Enter", "to close.", th)
}

var helpKeys = []struct {
	title string
	keys  [][2]string
}{
	{"Everywhere", [][2]string{{"1 to 5", "Go to a tab (Tab and Shift+Tab also work)"}, {"B", "Export a backup file"},
		{"I", "Import a backup file"}, {"?", "This help"}, {"Q", "Quit. A running chronometer keeps counting"}}},
	{"Chronometer", [][2]string{{"Space", "Start, pause and resume"}, {"S", "Stop and save the session"},
		{"D", "Discard the time"}, {"Left, Right", "Choose the subject"}, {"N", "New subject"}}},
	{"Planner", [][2]string{{"Up, Down", "Choose a subject"}, {"Enter", "Start a session on it"}, {"E", "Edit it"}}},
	{"Statistics", [][2]string{{"Left, Right", "Change the period"}, {"F", "Filter by subject"}, {"Up, Down", "Scroll"}}},
	{"Sessions", [][2]string{{"Up, Down", "Choose a session"}, {"Enter or E", "Edit it"}, {"Del or X", "Delete it"},
		{"A", "Log a past session"}, {"F", "Filter by subject"}, {"O", "Show older days"}}},
	{"Subjects", [][2]string{{"Arrows", "Choose a subject"}, {"Enter", "Start a session on it"}, {"E", "Edit it"},
		{"Del or X", "Delete it"}, {"N", "New subject"}}},
}

type Help struct{ top int }

func (hp *Help) kind() int { return 4 }

// lines: a heading has no text (ok false); an empty heading is the blank line between two groups.
func (hp *Help) lines() []struct {
	key, text string
	ok        bool
} {
	type line = struct {
		key, text string
		ok        bool
	}
	var out []line
	for _, g := range helpKeys {
		out = append(out, line{g.title, "", false})
		for _, k := range g.keys {
			out = append(out, line{k[0], k[1], true})
		}
		out = append(out, line{"", "", false})
	}
	return out[:len(out)-1]
}

func (hp *Help) key(k string) bool {
	switch k {
	case "down":
		hp.top++
	case "pgdn":
		hp.top += 8
	case "up":
		hp.top = max(0, hp.top-1)
	case "pgup":
		hp.top = max(0, hp.top-8)
	default:
		return k == "esc" || k == "enter" || k == "q" || k == "?" || k == "h" || k == "f1"
	}
	return false
}

func (hp *Help) draw(cv *Canvas, th *Theme) {
	lines := hp.lines()
	dw := min(cv.W-4, 76)
	dh := min(len(lines)+4, cv.H-2)
	room := dh - 4
	hp.top = max(0, min(hp.top, len(lines)-room))
	x, y := fd(cv.W-dw, 2), fd(cv.H-dh, 2)
	panel(cv, x, y, dw, dh, th, "Keys", th.Accent, true)
	a, b := pyRange(len(lines), hp.top, hp.top+room)
	for i, l := range lines[a:b] {
		row := y + 2 + i
		if !l.ok {
			cv.PutA(x+3, row, l.key, th.Title, Bold)
		} else if l.key != "" {
			cv.PutA(x+5, row, l.key+strings.Repeat(" ", max(0, 13-utf8.RuneCountInString(l.key))), th.Accent, Bold)
			cv.Put(x+19, row, clip(l.text, dw-22), th.Text)
		}
	}
	more := ""
	if len(lines) > room {
		more = "  Up and Down scroll."
	}
	cv.Put(x+3, y+dh-2, "Esc closes this help."+more, th.Soft)
}
