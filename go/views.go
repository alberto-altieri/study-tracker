// The five tabs of the console look: Chronometer, Planner, Statistics, Sessions and Subjects.

package main

import (
	"math"
	"sort"
	"strconv"
	"strings"
)

// Page is what a tab drew: a canvas as tall as its content, and the rows that should stay in view.
type Page struct {
	cv    *Canvas
	focus *[2]int
}

// ---- drawing helpers shared by the tabs -------------------------------------------------------------------------

// panel is a thin frame that clears what is behind it. Content goes at (x + 2, y + 1), w - 4 columns wide.
func panel(cv *Canvas, x, y, w, h int, th *Theme, title string, edge int32, double bool) {
	cv.Fill(x, y, w, h, th.Bg)
	if edge == NC {
		edge = th.Line
	}
	cv.Box(x, y, w, h, edge, th.Bg, double, title, th.Title, 0)
}

// press is a quiet hint such as "Press Space to start." with the key in the accent colour. Returns its width.
func press(cv *Canvas, x, y int, key, rest string, th *Theme) int {
	cv.Put(x, y, "Press ", th.Soft)
	cv.PutA(x+6, y, key, th.Accent, Bold)
	cv.Put(x+6+textWidth(key), y, " "+rest, th.Soft)
	return pressWidth(key, rest)
}

func pressWidth(key, rest string) int { return 6 + textWidth(key) + 1 + textWidth(rest) }

// tabLabel: the current tab or period is amber, bold and underlined, the others are grey.
func tabLabel(cv *Canvas, x, y int, text string, active bool, th *Theme) {
	if active {
		cv.PutA(x, y, text, th.Accent, Bold|Under)
	} else {
		cv.Put(x, y, text, th.Soft)
	}
}

// pill is the pace label: coloured by how hard the pace is, and always spelled out.
func pill(cv *Canvas, x, y int, text, kind string, th *Theme) int {
	bg, fg := th.OkBg, th.Ok
	switch kind {
	case "warm":
		bg, fg = th.WarnBg, th.Warn
	case "hot":
		bg, fg = th.HotBg, th.Hot
	}
	cv.PutBA(x, y, " "+text+" ", fg, bg, Bold)
	return len(text) + 2
}

// valueLine: name on the left in soft text, value on the right.
func valueLine(cv *Canvas, x, y, w int, name, value string, th *Theme, strong bool) {
	cv.Put(x, y, clip(name, w), th.Soft)
	shown := clip(value, max(0, w-textWidth(name)-1))
	var attrs uint8
	if strong {
		attrs = Bold
	}
	cv.PutA(x+w-textWidth(shown), y, shown, th.Text, attrs)
}

type span struct{ x, w int }

// columnSpans: where each of parts equal columns that together fill width begins, and how wide it is.
func columnSpans(width, parts, gap int) []span {
	room := width - gap*(parts-1)
	each, extra := fd(room, parts), room-fd(room, parts)*parts
	var spans []span
	x := 0
	for i := 0; i < parts; i++ {
		size := each
		if i < extra {
			size++
		}
		spans = append(spans, span{x, size})
		x += size + gap
	}
	return spans
}

// ---- the chronometer tab ----------------------------------------------------------------------------------------

func timerState(t *Timer) string {
	switch {
	case t == nil:
		return "ready"
	case t.StartedAt != 0:
		return "running"
	}
	return "paused"
}

func lampColour(state string, th *Theme) int32 {
	switch state {
	case "running":
		return th.Chart
	case "paused":
		return th.Accent
	}
	return th.Faint
}

func displayRows(size int) int { return size + 2 }

// caseHeight: the frame, title, display, subject and message with a blank row between (and a summary).
func caseHeight(size int, withSummary bool) int {
	h := 2 + 1 + 1 + displayRows(size) + 1 + 1 + 1 + 1
	if withSummary {
		h += 2
	}
	return h
}

// pickSize is the height in rows of the biggest digits that fit a case w columns wide and h rows tall.
func pickSize(text string, w, h int, withSummary bool) int {
	for rows := MaxDigitRows; rows > MinDigitRows; rows-- {
		if clockWidth(rows, text)+8 <= w && caseHeight(rows, withSummary) <= h {
			return rows
		}
	}
	return MinDigitRows
}

func (app *App) drawCase(cv *Canvas, x, y, w, h int, withSummary bool) {
	th := app.th
	timer := app.model.Timer
	state := timerState(timer)
	nowText := clockText(app.elapsed())
	size := pickSize(nowText, w, h, withSummary)
	edge := th.Line
	if state != "ready" {
		edge = lampColour(state, th)
	}
	panel(cv, x, y, w, h, th, "", edge, false)
	// the rows, top to bottom: title, display, subject and message (and summary); spare rows go around the display
	blocks := []int{1, displayRows(size), 1, 1}
	if withSummary {
		blocks = append(blocks, 1)
	}
	gaps := []int{1, 1, 1, 1}[:len(blocks)-1]
	used := 0
	for _, b := range blocks {
		used += b
	}
	for _, g := range gaps {
		used += g
	}
	slack := max(0, h-2-used)
	gaps[0] += slack - slack/2
	gaps[1] += slack / 2
	var rows []int
	at := y + 1
	for i, height := range blocks {
		rows = append(rows, at)
		at += height
		if i < len(gaps) {
			at += gaps[i]
		}
	}
	titleRow, displayY, pickRow, messageRow := rows[0], rows[1], rows[2], rows[3]
	// the state strip: the name of the state is always spelled out, the colour only adds to it
	cv.Put(x+3, titleRow, "Chronometer", th.Soft)
	label := map[string]string{"ready": "Ready", "running": "Running", "paused": "Paused"}[state]
	dot := th.Soft
	if state != "ready" {
		dot = lampColour(state, th)
	}
	cv.Put(x+w-4-len(label)-2, titleRow, "●", dot)
	cv.PutA(x+w-4-len(label), titleRow, label, th.Text, Bold)
	// the readout, straight on the black screen: lit in the colour of the subject, switched-off segments barely visible
	cw := clockWidth(size, nowText)
	subject := app.pick
	if timer != nil {
		subject = timer.SID
	}
	lit := th.Accent
	if subject != "" {
		lit = th.subject(app.subjectColour(subject))
	}
	if state == "paused" {
		lit = mix(lit, th.Bg, 0.3)
	} else if state == "ready" {
		lit = mix(lit, th.Bg, 0.45)
	}
	ghost := int32(NC)
	if app.depth == 24 || app.depth == 256 {
		ghost = th.Ghost
	}
	dx := x + fd(w-cw, 2)
	drawClock(cv, dx, displayY, nowText, size, lit, ghost)
	gap := digitGap(size)
	pair := digitWidth(size)*2 + gap
	step := pair + colonWidth(size) + 2*gap
	for i, name := range []string{"HOURS", "MIN", "SEC"} {
		cv.Put(dx+i*step+fd(pair-len(name), 2), displayY+size+1, name, th.Soft)
	}
	// below the display: the subject and one quiet line (the keys are in the footer)
	pickText := app.nameOf(subject)
	swatch := th.None
	if subject != "" {
		swatch = th.subject(app.subjectColour(subject))
	}
	shown := clip(pickText, w-16)
	sx := x + fd(w-(textWidth(shown)+8), 2)
	cv.PutA(sx, pickRow, "◄", th.Accent, Bold)
	cv.Put(sx+2, pickRow, "●", swatch)
	cv.PutA(sx+4, pickRow, shown, th.Text, Bold)
	cv.PutA(sx+5+textWidth(shown), pickRow, "►", th.Accent, Bold)
	message, colour := "Press Space to start.", th.Soft
	if state == "ready" {
		if app.saved != "" {
			message, colour = app.saved, th.Ok
		}
	} else {
		verb := "resumes"
		if state == "running" {
			verb = "pauses"
		}
		message = "Space " + verb + ". S stops and saves. D discards."
	}
	cv.Put(x+fd(w-textWidth(clip(message, w-4)), 2), messageRow, clip(message, w-4), colour)
	if withSummary {
		book := app.summary()
		line := "Today " + dur(book.Today) + "   This week " + dur(book.Week) + "   Streak " + plural(int64(book.Streak), "day")
		cv.Put(x+fd(w-textWidth(clip(line, w-4)), 2), rows[4], clip(line, w-4), th.Soft)
	}
}

// dialSize is the rows of the stopwatch beside the chronometer (0: no room). Today and This week keep 16 rows.
func dialSize(w, h int) int {
	rows := min(15, fd(w-1, 2), h-17)
	rows -= 1 - int(floorMod(int64(rows), 2))
	if rows >= 7 {
		return rows
	}
	return 0
}

// drawSide: a thin stopwatch (its outline shows the state and its hand goes once round for every hour on the
// chronometer), then today and this week.
func (app *App) drawSide(cv *Canvas, x, y, w, h int) {
	th := app.th
	if dial := dialSize(w, h); dial != 0 {
		state := timerState(app.model.Timer)
		outline := th.Line
		if state != "ready" {
			outline = lampColour(state, th)
		}
		_, used := drawStopwatch(cv, x+fd(w-stopwatchWidth(dial), 2), y, dial, outline, th.Text, app.elapsed())
		y, h = y+used+1, h-used-1
	}
	summary := app.summary()
	rows := summary.Split
	shown := max(0, min(len(rows), 5, h-10))
	more := len(rows) > shown && shown > 0
	ph := 5 + shown
	if more {
		ph++
	}
	ph = min(ph, h-5)
	panel(cv, x, y, w, ph, th, "Today", NC, false)
	cv.PutA(x+2, y+1, dur(summary.Today), th.Text, Bold)
	cv.Put(x+2, y+2, clip(plural(int64(summary.Count), "session")+" logged today", w-4), th.Soft)
	for i, item := range rows[:shown] {
		cv.Put(x+2, y+3+i, "●", th.subject(app.subjectColour(item.ID)))
		cv.Put(x+4, y+3+i, clip(app.nameOf(item.ID), w-4-10), th.Text)
		cv.Put(x+w-2-len(dur(item.Sec)), y+3+i, dur(item.Sec), th.Soft)
	}
	if more {
		cv.Put(x+4, y+3+shown, clip("and "+strconv.Itoa(len(rows)-shown)+" more", w-6), th.Faint)
	}
	y2, h2 := y+ph, h-ph
	if h2 < 11 {
		h2 = min(h2, 5) // no room for the chart: the panel is only as tall as its text
	}
	panel(cv, x, y2, w, h2, th, "This week", NC, false)
	week := 0.0
	for _, d := range summary.WeekDays {
		week += d.Sec
	}
	cv.PutA(x+2, y2+1, dur(week), th.Text, Bold)
	cv.Put(x+2, y2+2, clip("Last week: "+dur(summary.LastWeek), w-4), th.Soft)
	cv.Put(x+2, y2+3, clip("Streak: "+plural(int64(summary.Streak), "day"), w-4), th.Soft)
	if chartH := h2 - 6; chartH >= 5 {
		barChart(cv, x+2, y2+5, w-4, chartH, summary.WeekDays, th, NC, false)
	}
}

func (app *App) viewChrono(w, h int) Page {
	th := app.th
	cv := newCanvas(w, h, th.Text, th.Bg, false)
	side := 0
	if w >= 96 {
		side = max(30, min(44, int(float64(w)*0.27)))
	}
	if side > 30 {
		// bigger digits matter more than a roomy side column: give up width when that lets the next size fit
		text := clockText(app.elapsed())
		if pickSize(text, w-31, h, false) > pickSize(text, w-side-1, h, false) {
			side = 30
		}
	}
	left := w - side
	if side != 0 {
		left--
	}
	app.drawCase(cv, 0, 0, left, h, side == 0)
	if side != 0 {
		app.drawSide(cv, left+1, 0, side, h)
	}
	return Page{cv: cv}
}

// ---- empty states and the planner ------------------------------------------------------------------------------

func emptyState(cv *Canvas, y, w int, th *Theme, title, text, key, action string) int {
	inner := min(w, 64)
	x := fd(w-inner, 2)
	lines := wrap(text, inner-6)
	height := len(lines) + 6
	panel(cv, x, y, inner, height, th, "", NC, false)
	cv.PutA(x+fd(inner-textWidth(title), 2), y+1, title, th.Text, Bold)
	for i, line := range lines {
		cv.Put(x+fd(inner-textWidth(line), 2), y+2+i, line, th.Soft)
	}
	press(cv, x+fd(inner-pressWidth(key, action), 2), y+3+len(lines), key, action, th)
	return height
}

// selectionMark highlights the rows of the selected entry: a lighter background and an amber bar on its left edge.
func selectionMark(cv *Canvas, x, y0, y1, w int, th *Theme) {
	cv.Fill(x, y0, w, y1-y0, th.Sel)
	for yy := y0; yy < y1; yy++ {
		cv.PutBA(x, yy, "▌", th.Accent, th.Sel, 0)
	}
}

type fact struct{ name, value string }

func plannerFacts(o *Outlook) []fact {
	days := strconv.Itoa(o.Days)
	if o.Days == 0 {
		days = "Exam today"
	}
	week := "Before the exam"
	if o.Days >= 7 {
		week = "Per week"
	}
	today := "Done"
	if isOpen(o) {
		today = dur(o.TodayLeft)
	}
	return []fact{{"Days left", days}, {"Per day", dur(o.PerDay)}, {week, dur(o.PerWeek)}, {"Left today", today}}
}

func totalsLine(active []*Outlook) string {
	var today, day, week float64
	for _, o := range active {
		today += o.TodayLeft
		day += o.PerDay
		week += o.PerWeek
	}
	return "All subjects together: " + dur(today) + " left today, " + dur(day) + " a day, " + dur(week) + " over the coming week."
}

func groupInfo(o *Outlook) string {
	s := o.S
	switch o.Status {
	case "incomplete":
		var missing []string
		if s.Goal == 0 {
			missing = append(missing, "planned hours")
		}
		if s.Exam == "" {
			missing = append(missing, "an exam date")
		}
		lead := ""
		if o.HasDays {
			lead = daysText(o.Days) + ". "
		}
		return lead + "Needs " + strings.Join(missing, " and ") + "."
	case "done":
		tail := ""
		if o.HasDays {
			tail = ". " + daysText(o.Days)
		}
		return dur(o.Done) + " studied" + tail + "."
	}
	exam, _ := parseDay(s.Exam)
	return dur(o.Done) + " studied, exam on " + shortDay(exam) + "."
}

// plannerEntry draws one ranked subject: its pace, the hours it needs and how far along it is. Returns the rows used.
func (app *App) plannerEntry(cv *Canvas, x, y, w int, o *Outlook, rank int, selected bool) int {
	th := app.th
	s := o.S
	iw := w - 4
	wide := iw >= 70
	rows := 5
	if wide {
		rows = 4
	}
	if selected {
		selectionMark(cv, x, y, y+rows, w, th)
	}
	cv.PutA(x+2, y, strconv.Itoa(rank), th.Soft, Bold)
	cv.Put(x+5, y, "●", th.subject(s.Color, true))
	level, text := pace(o)
	name := clip(s.Name, iw-12-len(text))
	cv.PutA(x+7, y, name, th.Text, Bold)
	pill(cv, x+8+textWidth(name), y, text, level, th)
	facts := plannerFacts(o)
	row := y + 3
	if wide {
		fx := x + 7
		for _, f := range facts {
			cv.Put(fx, y+1, f.name, th.Soft)
			cv.PutA(fx+len(f.name)+1, y+1, f.value, th.Text, Bold)
			fx += len(f.name) + len(f.value) + 4
		}
		row = y + 2
	} else {
		for i, f := range facts {
			fx := x + 7 + (i%2)*fd(iw-5, 2)
			cv.Put(fx, y+1+i/2, f.name, th.Soft)
			cv.PutA(fx+len(f.name)+1, y+1+i/2, f.value, th.Text, Bold)
		}
	}
	mw := max(10, min(fd(iw, 3), 36))
	fraction := 0.0
	if s.Goal != 0 {
		fraction = o.Done / (s.Goal * 3600)
	}
	meter(cv, x+7, row, mw, fraction, th.subject(s.Color, true), th.Faint)
	cv.Put(x+8+mw, row, clip(dur(o.Done)+" of "+hoursText(s.Goal)+" studied", iw-mw-8), th.Soft)
	exam, _ := parseDay(s.Exam)
	detail := "Exam on " + shortDay(exam) + ". Difficulty: " + strings.ToLower(DifficultyName[difficultyOr2(s)]) + "."
	cv.Put(x+7, row+1, clip(detail, iw-7), th.Soft)
	return rows
}

func (app *App) viewPlanner(w, h int) Page {
	th := app.th
	cv := newCanvas(w, 0, th.Text, th.Bg, true)
	cv.Put(0, 0, "What to study next", th.Soft)
	y := 2
	if len(app.model.Subjects) == 0 {
		emptyState(cv, y, w, th, "No subjects yet", "Add a subject with its planned hours, exam date and difficulty to get a suggestion.",
			"N", "to add a subject.")
		return Page{cv: cv}
	}
	plan := app.plan()
	active := plan.Active
	order := plan.order()
	cur := max(0, min(app.cursor["planner"], len(order)-1))
	app.cursor["planner"] = cur
	spans := map[int][2]int{}
	busy := app.model.Timer != nil
	if len(active) > 0 {
		first := active[0]
		colour := th.subject(first.S.Color, true)
		btn := pressWidth("Enter", "to start.")
		lines := wrap(reason(first), max(10, w-8-btn))
		height := 4 + len(lines)
		cv.VLine(0, y, height, "▌", colour)
		lead := "Today is covered. To get ahead"
		if isOpen(first) {
			lead = "Focus on"
		}
		cv.Put(3, y+1, lead, th.Soft)
		cv.PutA(3, y+2, clip(first.S.Name, w-btn-8), th.Text, Bold|Under)
		for i, line := range lines {
			cv.Put(3, y+3+i, line, th.Text)
		}
		if !busy {
			press(cv, w-btn-2, y+2, "Enter", "to start.", th)
		}
		y += height + 1
	}
	if busy {
		cv.Put(0, y, clip("A session is already open. Stop or discard it on the Chronometer tab before starting another.", w), th.Warn)
		y++
	}
	if len(active) > 1 {
		for _, text := range wrap(totalsLine(active), w) {
			cv.Put(0, y, text, th.Soft)
			y++
		}
	}
	if len(active) > 0 {
		y++
		per := 5
		if w-6 >= 70 {
			per = 4
		}
		panel(cv, 0, y, w, len(active)*(per+1)+1, th, "Ranking", NC, false)
		ey := y + 1
		for i, o := range active {
			used := app.plannerEntry(cv, 1, ey, w-2, o, i+1, cur == i)
			spans[i] = [2]int{ey, ey + used}
			ey += used
			if i < len(active)-1 {
				cv.Put(2, ey, strings.Repeat("─", max(0, w-4)), th.Faint)
			}
			ey++
		}
		y = ey + 1
		for _, text := range wrap("The order weighs the hours a day each subject needs, how close its exam is and how hard it is. "+
			"A subject moves down once its hours for today are done.", w) {
			cv.Put(0, y, text, th.Soft)
			y++
		}
		for _, text := range wrap("Pace: under 2 h a day is on track, 2 to 4 h is intense, 4 h or more is critical. "+
			"A hard subject counts about a quarter more, an easy one about a quarter less.", w) {
			cv.Put(0, y, text, th.Soft)
			y++
		}
		y++
	}
	index := len(active)
	for _, g := range [][2]string{{"Add details to rank these", "incomplete"}, {"Planned hours reached", "done"}, {"Exam passed", "past"}} {
		var items []*Outlook
		for _, o := range plan.All {
			if o.Status == g[1] {
				items = append(items, o)
			}
		}
		if len(items) == 0 {
			continue
		}
		panel(cv, 0, y, w, len(items)+2, th, g[0], NC, false)
		for i, o := range items {
			row := y + 1 + i
			if cur == index {
				selectionMark(cv, 1, row, row+1, w-2, th)
			}
			spans[index] = [2]int{row, row + 1}
			index++
			cv.Put(3, row, "●", th.subject(o.S.Color, true))
			cv.PutA(5, row, clip(o.S.Name, fd(w, 3)), th.Text, Bold)
			cv.Put(6+fd(w, 3), row, clip(groupInfo(o), w-9-fd(w, 3)), th.Soft)
		}
		y += len(items) + 3
	}
	page := Page{cv: cv}
	if f, ok := spans[cur]; ok {
		page.focus = &f
	}
	return page
}

// ---- the statistics tab -----------------------------------------------------------------------------------------

func caption(cv *Canvas, x, y, w int, text string, th *Theme) { cv.Put(x, y, clip(text, w), th.Soft) }

func peak(items []Bar) Bar {
	best := items[0]
	for _, it := range items {
		if it.Sec > best.Sec {
			best = it
		}
	}
	return best
}

// drawCalendar: the last twelve months, one mark per day, Monday at the top. Returns the rows used.
func (app *App) drawCalendar(cv *Canvas, x, y, w int, rows []Row) int {
	th, today := app.th, app.today()
	first := mondayOf(today) - 7*52
	days := perDay(rows)
	cell := 1
	if w-5 >= 53*2 {
		cell = 2
	}
	gx := x + 4
	end := -1
	for i := 0; i < 53; i++ {
		day := first + Day(i*7+6)
		_, m, _ := day.civil()
		_, pm, _ := (day - 7).civil()
		if i > 0 && m != pm && gx+i*cell > end {
			cv.Put(gx+i*cell, y, Months[m-1][:3], th.Soft)
			end = gx + i*cell + 4
		}
	}
	for _, r := range []struct {
		row  int
		name string
	}{{0, "Mon"}, {2, "Wed"}, {4, "Fri"}} {
		cv.Put(x, y+1+r.row, r.name, th.Soft)
	}
	glyph := func(level int) (string, int32) {
		if level == 0 {
			return levelGlyphs[0], th.Faint
		}
		return levelGlyphs[level], th.Heat[level]
	}
	for i := 0; i < 53; i++ {
		for r := 0; r < 7; r++ {
			day := first + Day(i*7+r)
			if day > today {
				continue
			}
			g, c := glyph(heatLevel(days.Sum[day]))
			cv.Put(gx+i*cell, y+1+r, g, c)
		}
	}
	lx := x
	for level, text := range []string{"None", "Under 1 h", "1 to 2 h", "2 to 4 h", "4 h or more"} {
		g, c := glyph(level)
		cv.Put(lx, y+9, g, c)
		cv.Put(lx+2, y+9, text, th.Soft)
		lx += len(text) + 5
	}
	return 10
}

type tileNote struct {
	arrow bool
	line  string
}

func statTile(cv *Canvas, x, y, w, h int, th *Theme, name, value string, notes []tileNote) {
	panel(cv, x, y, w, h, th, "", NC, false)
	cv.Put(x+2, y+1, clip(name, w-4), th.Soft)
	cv.PutA(x+2, y+2, clip(value, w-4), th.Text, Bold)
	for i, n := range notes {
		cv.Put(x+2, y+3+i, clip(n.line, w-4), th.Soft)
		if n.arrow {
			first := []rune(n.line)[0]
			colour := th.Warn
			if first == '▲' {
				colour = th.Ok
			}
			cv.Put(x+2, y+3+i, string(first), colour)
		}
	}
}

type tile struct {
	name, value, note string
	arrow             bool
}

// statTiles: the five figures at the top of the statistics.
func statTiles(st *Stats) []tile {
	note, arrow := plural(int64(len(st.Shown)), "session"), false
	if st.HasChange {
		if st.ChangeDiff > -60 && st.ChangeDiff < 60 {
			note = "Same as the " + strconv.Itoa(st.ChangeSpan) + " days before"
		} else {
			sign, word, size := "▼", "less", math.Abs(st.ChangeDiff) // (also when it is not a number, like Python)
			if st.ChangeDiff > 0 {
				sign, word, size = "▲", "more", st.ChangeDiff
			}
			note = sign + " " + dur(size) + " " + word + " than the " + strconv.Itoa(st.ChangeSpan) + " days before"
			arrow = true
		}
	}
	average := 0.0
	if len(st.Shown) > 0 {
		average = st.Total / float64(len(st.Shown))
	}
	longest, when := 0.0, "None in this period"
	if st.Longest != nil {
		longest, when = st.Longest.S.Seconds, shortDay(st.Longest.Day)
	}
	return []tile{
		{"Total time", dur(st.Total), note, arrow},
		{"Daily average", dur(st.Total / float64(st.Count)), "over " + plural(int64(st.Count), "day"), false},
		{"Days studied", strconv.Itoa(st.Active) + " of " + strconv.Itoa(st.Count),
			strconv.FormatInt(halfUp(float64(st.Active)/float64(st.Count)*100), 10) + "% of days", false},
		{"Average session", dur(average), plural(int64(len(st.Shown)), "session"), false},
		{"Longest session", dur(longest), when, false}}
}

func (app *App) viewStats(w, h int) Page {
	th, today := app.th, app.today()
	cv := newCanvas(w, 0, th.Text, th.Bg, true)
	if len(app.model.Sessions) == 0 {
		emptyState(cv, 1, w, th, "Nothing to measure yet", "Time your first session and the statistics will appear here.",
			"1", "to open the chronometer.")
		return Page{cv: cv}
	}
	x := 0
	for _, r := range ranges {
		tabLabel(cv, x, 0, r[1], r[0] == app.rng, th)
		x += len(r[1]) + 3
	}
	chooser := "Subject  ◄ " + app.filterLabel(app.statsSubject) + " ►"
	cv.Put(max(x+2, w-textWidth(chooser)), 0, clip(chooser, w-x-2), th.Text)
	st := app.stats()
	if st == nil {
		cv.Put(0, 2, "No time recorded for this subject yet.", th.Soft)
		return Page{cv: cv}
	}
	if st.Start == today {
		cv.Put(0, 1, shortDay(st.Start), th.Soft)
	} else {
		cv.Put(0, 1, shortDay(st.Start)+" to "+shortDay(today), th.Soft)
	}
	tiles := statTiles(st)
	cols := 3
	if w >= 100 {
		cols = 5
	}
	spans := columnSpans(w, cols, 1)
	var notes [][]tileNote
	tileH := 0
	for _, t := range tiles {
		var n []tileNote
		for i, line := range wrap(t.note, spans[0].w-4) {
			if i < 3 {
				n = append(n, tileNote{t.arrow && i == 0, line})
			}
		}
		notes = append(notes, n)
		tileH = max(tileH, 4+len(n))
	}
	y := 3
	for i, t := range tiles {
		r, c := i/cols, i%cols
		statTile(cv, spans[c].x, y+r*tileH, spans[c].w, tileH, th, t.name, t.value, notes[i])
	}
	y += tileH*((len(tiles)+cols-1)/cols) + 1

	series := st.Series
	chartRows := max(10, min(18, fd((h-12)*2, 3)))
	panel(cv, 0, y, w, chartRows+2, th, "Study time per "+series.Unit, NC, false)
	barChart(cv, 2, y+1, w-4, chartRows, series.Items, th, NC, series.Unit == "day" && len(series.Items) == 7)
	y += chartRows + 3

	// by subject and records, side by side when there is room
	side := w >= 90
	spans = []span{{0, w}, {0, w}}
	if side {
		spans = columnSpans(w, 2, 1)
	}
	by := st.BySubject
	byH := 3 + 2*max(1, len(by))
	type record struct{ name, value, when string }
	best, bestWhen := "None", ""
	if st.HasBest {
		best, bestWhen = dur(st.BestSec), shortDay(st.BestDay)
	}
	records := []record{{"Longest session", dur(st.Record.S.Seconds), shortDay(st.Record.Day)}, {"Best day", best, bestWhen},
		{"Current streak", plural(int64(st.StreakNow), "day"), ""}, {"Longest streak", plural(int64(st.StreakBest), "day"), ""},
		{"All-time total", dur(st.AllTotal), "since " + shortDay(st.First)}}
	per := 2
	if spans[1].w >= 44 {
		per = 1
	}
	recH := 3 + len(records)*per
	height := max(byH, recH)
	x0, w0 := spans[0].x, spans[0].w
	if side {
		panel(cv, x0, y, w0, height, th, "By subject", NC, false)
	} else {
		panel(cv, x0, y, w0, byH, th, "By subject", NC, false)
	}
	caption(cv, x0+2, y+1, w0-4, "Share of the time in this period", th)
	for i, e := range by {
		row := y + 2 + 2*i
		cv.Put(x0+2, row, "●", th.subject(app.subjectColour(e.ID)))
		pct := int64(0)
		if st.Total != 0 {
			pct = halfUp(e.Sec / st.Total * 100)
		}
		label := dur(e.Sec) + " (" + strconv.FormatInt(pct, 10) + "%)"
		cv.Put(x0+4, row, clip(app.nameOf(e.ID), w0-8-len(label)), th.Text)
		cv.Put(x0+w0-2-len(label), row, label, th.Soft)
		share := 0.0
		if st.Total != 0 {
			share = e.Sec / st.Total
		}
		meter(cv, x0+2, row+1, w0-4, share, th.subject(app.subjectColour(e.ID)), th.Faint)
	}
	if len(by) == 0 {
		cv.Put(x0+2, y+2, "No study time in this period.", th.Text)
	}
	x1, w1, ry := spans[1].x, spans[1].w, y
	if !side {
		x1, w1, ry = 0, w, y+byH+1
	}
	if side {
		panel(cv, x1, ry, w1, height, th, "Records", NC, false)
	} else {
		panel(cv, x1, ry, w1, recH, th, "Records", NC, false)
	}
	caption(cv, x1+2, ry+1, w1-4, "From all your sessions, whatever the period", th)
	row := ry + 2
	for _, r := range records {
		if w1 >= 44 {
			value := r.value
			if r.when != "" {
				value += "  " + r.when
			}
			valueLine(cv, x1+2, row, w1-4, r.name, value, th, true)
			row++
		} else {
			valueLine(cv, x1+2, row, w1-4, r.name, r.value, th, true)
			if r.when != "" {
				cv.Put(x1+2, row+1, r.when, th.Soft)
			}
			row += 2
		}
	}
	if side {
		y += height + 1
	} else {
		y = ry + recH + 1
	}

	// the weekday and hour charts
	small := max(9, chartRows-4)
	pair := w >= 100
	spans = []span{{0, w}, {0, w}}
	if pair {
		spans = columnSpans(w, 2, 1)
	}
	panel(cv, spans[0].x, y, spans[0].w, small+3, th, "By weekday", NC, false)
	text := "Average per day"
	if st.Total != 0 {
		text = "Average per day. " + peak(st.Weekdays).Name + " is your strongest."
	}
	caption(cv, spans[0].x+2, y+1, spans[0].w-4, text, th)
	barChart(cv, spans[0].x+2, y+2, spans[0].w-4, small, st.Weekdays, th, NC, true)
	y2 := y + small + 4
	if pair {
		y2 = y
	}
	panel(cv, spans[1].x, y2, spans[1].w, small+3, th, "By time of day", NC, false)
	text = "Total time in each hour"
	if st.Total != 0 {
		text = "Your busiest hour is " + peak(st.Hours).Name + "."
	}
	caption(cv, spans[1].x+2, y2+1, spans[1].w-4, text, th)
	barChart(cv, spans[1].x+2, y2+2, spans[1].w-4, small, st.Hours, th, NC, false)
	y = y2 + small + 4

	panel(cv, 0, y, w, 13, th, "Study calendar", NC, false)
	caption(cv, 2, y+1, w-4, "The last 12 months. One mark per day, Monday at the top.", th)
	app.drawCalendar(cv, 2, y+2, w-4, st.Everything)
	return Page{cv: cv}
}

// ---- the sessions tab -------------------------------------------------------------------------------------------

// sessionList: the sessions to show, newest first, and the days they fall on.
func (app *App) sessionList() ([]Row, []Day) {
	flt := app.validFilter(app.logSubject)
	var found []Row
	for _, r := range app.model.Rows {
		if matches(r.S, flt) {
			found = append(found, r)
		}
	}
	sort.SliceStable(found, func(a, b int) bool { return -found[a].S.Start < -found[b].S.Start })
	var days []Day
	for _, r := range found {
		if len(days) == 0 || days[len(days)-1] != r.Day {
			days = append(days, r.Day)
		}
	}
	return found, days
}

// visibleSessions: the sessions of the days that are shown (the newest app.days of them), and all the days.
func (app *App) visibleSessions() ([]Row, []Day) {
	found, days := app.sessionList()
	keep := map[Day]bool{}
	for _, d := range days[:min(len(days), app.days)] {
		keep[d] = true
	}
	var flat []Row
	for _, r := range found {
		if keep[r.Day] {
			flat = append(flat, r)
		}
	}
	return flat, days
}

func (app *App) viewSessions(w, h int) Page {
	th, today := app.th, app.today()
	cv := newCanvas(w, 0, th.Text, th.Bg, true)
	found, days := app.sessionList()
	cv.Put(0, 0, plural(int64(len(found)), "session")+", "+dur(total(found))+" in total", th.Soft)
	chooser := "Subject  ◄ " + app.filterLabel(app.logSubject) + " ►"
	cv.Put(max(0, w-textWidth(chooser)), 0, clip(chooser, w), th.Text)
	y := 2
	if len(found) == 0 {
		text := "No sessions yet. Start the chronometer to record your first one."
		if len(app.model.Sessions) > 0 {
			text = "No sessions for this subject yet."
		}
		cv.Put(0, y, text, th.Soft)
		press(cv, 0, y+2, "A", "to log a past session.", th)
		return Page{cv: cv}
	}
	shown := days[:min(len(days), app.days)]
	flat, _ := app.visibleSessions()
	cur := max(0, min(app.cursor["sessions"], len(flat)-1))
	app.cursor["sessions"] = cur
	var focus *[2]int
	index := 0
	for _, day := range shown {
		var entries []Row
		for _, r := range flat {
			if r.Day == day {
				entries = append(entries, r)
			}
		}
		name := dayName(day, today)
		cv.PutA(0, y, name, th.Title, Bold)
		totalText := dur(total(entries))
		cv.Put(w-len(totalText), y, totalText, th.Soft)
		cv.Put(textWidth(name)+1, y, strings.Repeat("─", max(0, w-len(totalText)-textWidth(name)-3)), th.Faint)
		y++
		for _, r := range entries {
			if index == cur {
				selectionMark(cv, 0, y, y+1, w, th)
				focus = &[2]int{y, y + 1}
			}
			index++
			length := dur(r.S.Seconds)
			cv.Put(2, y, timeOf(r.S.Start), th.Soft)
			cv.Put(9, y, "●", th.subject(app.subjectColour(r.S.SID)))
			nm := clip(app.nameOf(r.S.SID), w-26)
			cv.Put(11, y, nm, th.Text)
			if lead := w - 2 - len(length) - 13 - textWidth(nm); lead > 2 {
				cv.Put(12+textWidth(nm), y, strings.Repeat("·", lead-1), th.Faint)
			}
			cv.PutA(w-2-len(length), y, length, th.Text, Bold)
			y++
		}
		y++
	}
	if len(days) > len(shown) {
		cv.Put(0, y, strconv.Itoa(len(days)-len(shown))+" older days not shown. Press O to show more.", th.Soft)
	}
	return Page{cv: cv, focus: focus}
}

// ---- the subjects tab -------------------------------------------------------------------------------------------

func subjectCols(w int) int {
	if w < 84 {
		return 1
	}
	if w < 126 {
		return 2
	}
	return 3
}

func (app *App) subjectLines(o *Outlook) []fact {
	s := o.S
	last, has := 0.0, false
	for _, r := range app.model.Rows {
		if r.S.SID == s.ID && (!has || r.S.Start > last) {
			last, has = r.S.Start, true
		}
	}
	difficulty := "Not set"
	if s.Difficulty != 0 {
		difficulty = DifficultyName[s.Difficulty]
	}
	details := []fact{{"Difficulty", difficulty}}
	if o.Status == "active" {
		week := "Before the exam"
		if o.Days >= 7 {
			week = "Per week"
		}
		details = append(details, fact{"Per day", dur(o.PerDay)}, fact{week, dur(o.PerWeek)})
	}
	when := "Not yet"
	if has && last != 0 {
		when = dayName(localDT(last).Day, app.today())
	}
	return append(details, fact{"Last studied", when})
}

func (app *App) subjectCard(cv *Canvas, x, y, w, h int, o *Outlook, selected bool) {
	th := app.th
	s := o.S
	colour := th.subject(s.Color, true)
	edge := th.Line
	if selected {
		edge = th.Accent
	}
	panel(cv, x, y, w, h, th, "", edge, selected)
	iw := w - 4
	cv.Put(x+2, y+1, "●", colour)
	cv.PutA(x+4, y+1, clip(s.Name, iw-2), th.Text, Bold)
	goal := s.Goal
	hours := fixed1(o.Done/3600) + "h"
	cv.PutA(x+2, y+2, hours, th.Text, Bold)
	text := "No goal set"
	if goal != 0 {
		// int() of it, whatever its size (only a file edited by hand holds so much time that it does not fit a number)
		percent, pct := o.Done*100/(goal*3600)+1e-9, "0"
		switch {
		case math.IsInf(percent, 1):
			pct = "inf"
		case percent != percent || math.IsInf(percent, -1):
		case math.Abs(percent) < 9e15:
			pct = strconv.FormatInt(int64(percent), 10)
		default:
			pct = strconv.FormatFloat(math.Trunc(percent), 'f', 0, 64)
		}
		text = "of " + numText(goal) + "h goal (" + pct + "%)"
	}
	cv.Put(x+3+len(hours), y+2, clip(text, iw-len(hours)-1), th.Soft)
	fraction := 0.0
	if goal != 0 {
		fraction = o.Done / (goal * 3600)
	}
	meter(cv, x+2, y+3, iw, fraction, colour, th.Faint)
	exam := "No exam date"
	if s.Exam != "" {
		exam = "Exam: " + s.Exam
	}
	cv.Put(x+2, y+4, clip(exam, iw), th.Soft)
	if s.Exam != "" {
		left := daysText(o.Days)
		cv.PutA(x+w-2-len(left), y+4, left, th.Text, Bold)
	}
	cv.Put(x+2, y+5, strings.Repeat("─", max(0, iw)), th.Faint)
	for i, f := range app.subjectLines(o) {
		valueLine(cv, x+2, y+6+i, iw, f.name, f.value, th, false)
	}
}

func cardHeight(o *Outlook) int {
	if o.Status == "active" {
		return 11
	}
	return 9
}

func (app *App) viewSubjects(w, h int) Page {
	th := app.th
	cv := newCanvas(w, 0, th.Text, th.Bg, true)
	subjects := app.model.Subjects
	cv.Put(0, 0, plural(int64(len(subjects)), "subject"), th.Soft)
	if len(subjects) == 0 {
		emptyState(cv, 2, w, th, "No subjects yet", "Add one, such as \"Maths Paper 2\", to see where your time goes.", "N", "to add a subject.")
		return Page{cv: cv}
	}
	cols := subjectCols(w)
	spans := columnSpans(w, cols, 1)
	outlooks := map[string]*Outlook{} // by id, like the Python edition: of two subjects with one id, the last wins
	for _, o := range app.plan().All {
		outlooks[o.S.ID] = o
	}
	cur := max(0, min(app.cursor["subjects"], len(subjects)-1))
	app.cursor["subjects"] = cur
	y := 2
	var focus *[2]int
	for start := 0; start < len(subjects); start += cols {
		group := subjects[start:min(len(subjects), start+cols)]
		height := 0
		for _, s := range group {
			height = max(height, cardHeight(outlooks[s.ID]))
		}
		for i, s := range group {
			selected := start+i == cur
			app.subjectCard(cv, spans[i].x, y, spans[i].w, height, outlooks[s.ID], selected)
			if selected {
				focus = &[2]int{y, y + height}
			}
		}
		y += height + 1
	}
	return Page{cv: cv, focus: focus}
}
