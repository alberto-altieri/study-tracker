// What the data says: subjects, sessions and the chronometer, and the planner and the statistics made from them
// (a port of the arithmetic of the web editions, by way of the Python console edition).

package main

import (
	"sort"
	"strconv"
)

type Subject struct {
	J          *J
	ID, Name   string
	Color      int
	Goal       float64 // planned hours; 0 when there is no plan
	Exam       string  // YYYY-MM-DD, or "" when there is no exam date
	Difficulty int     // 1 to 3; 0 when it is not set
}

type Session struct {
	J              *J
	ID, SID        string // SID: the subject, or "" for none
	Start, Seconds float64
}

// Row is a session and the day it began on.
type Row struct {
	Day Day
	S   *Session
}

type Timer struct {
	J                                  *J
	SID                                string
	Accumulated, StartedAt, FirstStart float64 // StartedAt is 0 while the chronometer is paused
}

type Model struct {
	Data     *J
	Subjects []*Subject
	Sessions []*Session // in the order of the file
	Rows     []Row
	Timer    *Timer // nil when no session is open
}

func buildModel(d *J) *Model {
	m := &Model{Data: d}
	for _, x := range d.get("subjects").A {
		s := &Subject{J: x, ID: x.get("id").text(), Name: x.get("name").text(), Color: int(x.get("color").I),
			Exam: x.get("examDate").text()}
		if g := x.get("goalHours"); !g.isNull() {
			s.Goal = g.num()
		}
		if dv := x.get("difficulty"); dv != nil && dv.K == JInt {
			s.Difficulty = int(dv.I)
		}
		m.Subjects = append(m.Subjects, s)
	}
	for _, x := range d.get("sessions").A {
		s := &Session{J: x, ID: x.get("id").text(), SID: x.get("subjectId").text(), Start: x.get("start").num(),
			Seconds: x.get("seconds").num()}
		m.Sessions = append(m.Sessions, s)
		m.Rows = append(m.Rows, Row{localDT(s.Start).Day, s})
	}
	if t := d.get("timer"); t.isObj() {
		m.Timer = &Timer{J: t, SID: t.get("subjectId").text(), Accumulated: t.get("accumulated").num(),
			StartedAt: t.get("startedAt").num(), FirstStart: t.get("firstStart").num()}
	}
	return m
}

func (m *Model) subject(id string) *Subject {
	if id == "" {
		return nil
	}
	for _, s := range m.Subjects {
		if s.ID == id {
			return s
		}
	}
	return nil
}

// ---- Python's max and min: the first argument wins unless the second is truly bigger (or smaller) -------------

func pyMax(a, b float64) float64 {
	if b > a {
		return b
	}
	return a
}

func pyMin(a, b float64) float64 {
	if b < a {
		return b
	}
	return a
}

// ---- the chronometer ---------------------------------------------------------------------------------------------

// elapsed is the time on the chronometer. now is in seconds since 1970.
func elapsed(t *Timer, now float64) float64 {
	if t == nil {
		return 0
	}
	if t.StartedAt != 0 {
		return t.Accumulated + pyMax(0, now-t.StartedAt/1000)
	}
	return t.Accumulated
}

func timerStart(d *J, subjectID string, now float64) bool {
	if !d.get("timer").isNull() {
		return false
	}
	ms := jInt(int64(now * 1000))
	t := jObj()
	if subjectID != "" && knownID(d.get("subjects").A, subjectID) {
		t.set("subjectId", jStr(subjectID))
	} else {
		t.set("subjectId", jNull())
	}
	t.set("accumulated", jInt(0))
	t.set("startedAt", ms)
	t.set("firstStart", ms)
	d.set("timer", t)
	return true
}

func timerToggle(d *J, now float64) bool {
	t := d.get("timer")
	if !t.isObj() {
		return false
	}
	if started := t.get("startedAt"); started.truthy() {
		// accumulated + max(0, now - startedAt): Python keeps a whole number whole when nothing is added
		if part := now - started.num()/1000; part > 0 {
			t.set("accumulated", jFloat(t.get("accumulated").num()+part))
		}
		t.set("startedAt", jNull())
	} else {
		t.set("startedAt", jInt(int64(now*1000)))
	}
	return true
}

// timerFinish stops the chronometer (seconds = 0 discards). With a firstStart, only the session that began then.
// Returns whether a session was saved.
func timerFinish(d *J, seconds int64, firstStart *float64) bool {
	t := d.get("timer")
	if !t.isObj() || (firstStart != nil && t.get("firstStart").num() != *firstStart) {
		return false
	}
	saved := false
	if seconds >= 1 {
		s := jObj()
		s.set("id", jStr(uid()))
		s.set("subjectId", t.get("subjectId"))
		s.set("start", t.get("firstStart"))
		s.set("seconds", jInt(seconds))
		if note := t.get("note"); note.truthy() {
			s.set("note", note)
		}
		list := d.get("sessions")
		list.A = append(list.A, s)
		saved = true
	}
	d.set("timer", jNull())
	return saved
}

// ---- totals ------------------------------------------------------------------------------------------------------

func total(rows []Row) float64 {
	sum := 0.0
	for _, r := range rows {
		sum += r.S.Seconds
	}
	return sum
}

// matches: a session of the subject a filter chooses ("" is every subject, "none" the sessions without one).
func matches(s *Session, filter string) bool {
	if filter == "" {
		return true
	}
	if filter == "none" {
		return s.SID == ""
	}
	return s.SID == filter
}

// DaySums is the time of each day, the days in the order they first appear (as a Python dict keeps them).
type DaySums struct {
	Days []Day
	Sum  map[Day]float64
}

func perDay(rows []Row) DaySums {
	out := DaySums{Sum: map[Day]float64{}}
	for _, r := range rows {
		if _, ok := out.Sum[r.Day]; !ok {
			out.Days = append(out.Days, r.Day)
		}
		out.Sum[r.Day] += r.S.Seconds
	}
	return out
}

func streaks(rows []Row, today Day) (current, best int) {
	set := map[Day]bool{}
	var days []Day
	for _, r := range rows {
		if r.Day <= today && !set[r.Day] {
			set[r.Day] = true
			days = append(days, r.Day)
		}
	}
	sort.Slice(days, func(a, b int) bool { return days[a] < days[b] })
	run := 0
	for i, d := range days {
		if i > 0 && days[i-1]+1 == d {
			run++
		} else {
			run = 1
		}
		if run > best {
			best = run
		}
	}
	day := today
	if !set[today] {
		day = today - 1
	}
	for set[day] {
		current++
		day--
	}
	return
}

// hourly spreads each session over the clock hours it covered.
func hourly(rows []Row) [24]float64 {
	var out [24]float64
	for _, r := range rows {
		at, left := r.S.Start, r.S.Seconds
		for guard := 0; left > 0 && guard < 1000; guard++ { // the first 1000 hours (six weeks) of a session
			d := localDT(at)
			part := pyMin(left, float64(3600-d.Minute*60-d.Second)-float64(d.Micro)/1e6)
			out[d.Hour] += part
			left -= part
			at += part * 1000
		}
	}
	return out
}

type Bar struct {
	Sec         float64
	Name, Label string
}

type Series struct {
	Unit  string
	Items []Bar
}

// periods: the bars of the main chart of the statistics, days for 7 and 30 days, months for the other two ranges.
func periods(key string, rows []Row, first, today Day) Series {
	if key == "7d" || key == "30d" {
		n := 7
		if key == "30d" {
			n = 30
		}
		days := perDay(rows)
		var items []Bar
		for i := 0; i < n; i++ {
			day := today + Day(i-n+1)
			_, m, d := day.civil()
			label := ""
			if n == 7 {
				label = Weekdays[day.weekday()][:3]
			} else if (n-1-i)%5 == 0 {
				label = strconv.Itoa(d) + " " + Months[m-1][:3]
			}
			items = append(items, Bar{days.Sum[day], Weekdays[day.weekday()][:3] + " " + strconv.Itoa(d) + " " + Months[m-1][:3], label})
		}
		return Series{"day", items}
	}
	type month struct{ y, m int }
	sums := map[month]float64{}
	for _, r := range rows {
		y, m, _ := r.Day.civil()
		sums[month{y, m}] += r.S.Seconds
	}
	ty, tm, _ := today.civil()
	fy, fm, _ := first.civil()
	back := 11
	if key != "12m" {
		back = (ty-fy)*12 + tm - fm
		if back < 5 {
			back = 5
		}
	}
	every := (back + 1 + 11) / 12
	var items []Bar
	for i := 0; i <= back; i++ {
		day := addMonths(today, i-back)
		y, m, _ := day.civil()
		label := ""
		if (back-i)%every == 0 {
			if m == 1 {
				label = strconv.Itoa(y)
			} else {
				label = Months[m-1][:3]
			}
		}
		items = append(items, Bar{sums[month{y, m}], Months[m-1] + " " + strconv.Itoa(y), label})
	}
	return Series{"month", items}
}

func heatLevel(sec float64) int {
	switch {
	case sec == 0:
		return 0
	case sec < 3600:
		return 1
	case sec < 7200:
		return 2
	case sec < 14400:
		return 3
	}
	return 4
}

// ---- the planner -------------------------------------------------------------------------------------------------

// Outlook is where one subject stands. The daily share is fixed each morning: what was still missing when the day
// began, spread evenly over the days left before the exam.
type Outlook struct {
	S                                *Subject
	Done                             float64
	HasDays                          bool
	Days                             int
	HasLeft                          bool
	Left, PerDay, PerWeek, TodayLeft float64
	Score                            float64
	Status                           string // active, incomplete, done or past
}

func outlook(s *Subject, rows []Row, today Day) *Outlook {
	o := &Outlook{S: s}
	doneToday := 0.0
	for _, r := range rows {
		if r.S.SID == s.ID {
			o.Done += r.S.Seconds
			if r.Day == today {
				doneToday += r.S.Seconds
			}
		}
	}
	if exam, ok := parseDay(s.Exam); s.Exam != "" && ok {
		o.HasDays, o.Days = true, int(exam-today)
	}
	planned := s.Goal * 3600
	if s.Goal != 0 {
		o.HasLeft, o.Left = true, pyMax(0, planned-o.Done)
	}
	switch {
	case o.HasDays && o.Days < 0:
		o.Status = "past"
	case o.HasLeft && o.Left == 0:
		o.Status = "done"
	case !o.HasLeft || !o.HasDays:
		o.Status = "incomplete"
	default:
		o.Status = "active"
		missing := pyMax(0, planned-(o.Done-doneToday))
		days := float64(o.Days)
		o.PerDay = missing / pyMax(1, days)
		o.PerWeek = o.PerDay * pyMin(7, pyMax(1, days))
		o.TodayLeft = pyMin(o.Left, pyMax(0, o.PerDay-doneToday))
		// more hours a day, a closer exam and a harder subject all raise the priority
		o.Score = o.PerDay / 3600 * DifficultyFactor[difficultyOr2(s)] * (1 + 7/pyMax(1, days))
	}
	return o
}

func difficultyOr2(s *Subject) int {
	if s.Difficulty == 0 {
		return 2
	}
	return s.Difficulty
}

// pace is the hours a day still needed, counted as more for a hard subject and less for an easy one. Under 2 is on
// track, 4 or more is critical.
func pace(o *Outlook) (level, text string) {
	load := o.PerDay / 3600 * (DifficultyFactor[difficultyOr2(o.S)] / DifficultyFactor[2])
	if load >= 4 {
		return "hot", "Critical pace"
	}
	if load >= 2 {
		return "warm", "Intense pace"
	}
	return "ok", "On track"
}

func isOpen(o *Outlook) bool { return o.Status == "active" && o.TodayLeft >= 60 }

func reason(o *Outlook) string {
	when := "The exam is in " + strconv.Itoa(o.Days) + " days"
	if o.Days == 0 {
		when = "The exam is today"
	} else if o.Days == 1 {
		when = "The exam is tomorrow"
	}
	how := ""
	if o.S.Difficulty == 3 {
		how = " and you marked it as hard"
	} else if o.S.Difficulty == 1 {
		how = " and you marked it as easy"
	}
	if o.TodayLeft >= 60 {
		return when + how + ". " + dur(o.TodayLeft) + " still to do today."
	}
	return when + how + ". " + dur(o.Left) + " still to do in total."
}

type Plan struct {
	All, Active []*Outlook
}

// makePlan: every subject's outlook, and the active ones in the order to study them.
func makePlan(subjects []*Subject, rows []Row, today Day) *Plan {
	p := &Plan{}
	for _, s := range subjects {
		o := outlook(s, rows, today)
		p.All = append(p.All, o)
		if o.Status == "active" {
			p.Active = append(p.Active, o)
		}
	}
	sort.SliceStable(p.Active, func(a, b int) bool {
		x, y := p.Active[a], p.Active[b]
		if isOpen(x) != isOpen(y) {
			return isOpen(x)
		}
		return -x.Score < -y.Score
	})
	return p
}

// order is every subject in the order the planner lists them: the ones to study first, then the rest.
func (p *Plan) order() []*Outlook {
	out := append([]*Outlook(nil), p.Active...)
	for _, status := range []string{"incomplete", "done", "past"} {
		for _, o := range p.All {
			if o.Status == status {
				out = append(out, o)
			}
		}
	}
	return out
}

// ---- the statistics ----------------------------------------------------------------------------------------------

type ByID struct {
	ID  string
	Sec float64
}

type Stats struct {
	First, Start, Begin Day
	Count               int
	Shown, Everything   []Row
	Total               float64
	Active              int
	Longest             *Row
	HasChange           bool
	ChangeSpan          int
	ChangeDiff          float64
	Series              Series
	BySubject           []ByID
	Weekdays, Hours     []Bar
	Record              Row
	HasBest             bool
	BestDay             Day
	BestSec             float64
	StreakNow           int
	StreakBest          int
	AllTotal            float64
}

// splitBy is the time of each subject in rows, the most first (subjects in the order they first appear, for ties).
func splitBy(rows []Row) []ByID {
	var out []ByID
	index := map[string]int{}
	for _, r := range rows {
		i, ok := index[r.S.SID]
		if !ok {
			i = len(out)
			index[r.S.SID] = i
			out = append(out, ByID{ID: r.S.SID})
		}
		out[i].Sec += r.S.Seconds
	}
	sort.SliceStable(out, func(a, b int) bool { return -out[a].Sec < -out[b].Sec })
	return out
}

func buildStats(rows []Row, key, filter string, today Day) *Stats {
	st := &Stats{}
	for _, r := range rows {
		if matches(r.S, filter) {
			st.Everything = append(st.Everything, r)
		}
	}
	if len(st.Everything) == 0 {
		return nil
	}
	st.First = today
	for _, r := range st.Everything {
		if r.Day < st.First {
			st.First = r.Day
		}
	}
	switch key {
	case "7d":
		st.Start = today - 6
	case "30d":
		st.Start = today - 29
	case "12m":
		st.Start = addMonths(today, -11)
	default:
		st.Start = st.First
	}
	active := map[Day]bool{}
	for _, r := range st.Everything {
		if st.Start <= r.Day && r.Day <= today {
			st.Shown = append(st.Shown, r)
			st.Total += r.S.Seconds
			active[r.Day] = true
		}
	}
	st.Begin = st.Start
	if st.First > st.Start {
		st.Begin = st.First // averages only count the days since you began
	}
	st.Count = int(today-st.Begin) + 1
	st.Active = len(active)
	for i := range st.Shown {
		if st.Longest == nil || st.Shown[i].S.Seconds > st.Longest.S.Seconds {
			st.Longest = &st.Shown[i]
		}
	}
	span := map[string]int{"7d": 7, "30d": 30}[key]
	if span != 0 && st.First < st.Start {
		earlier := 0.0
		for _, r := range st.Everything {
			if st.Start-Day(span) <= r.Day && r.Day < st.Start {
				earlier += r.S.Seconds
			}
		}
		st.HasChange, st.ChangeSpan, st.ChangeDiff = true, span, st.Total-earlier
	}
	st.Series = periods(key, st.Shown, st.First, today)
	st.BySubject = splitBy(st.Shown)
	var wdSum [7]float64
	var wdCount [7]int
	for day := st.Begin; day <= today; day++ {
		wdCount[day.weekday()]++
	}
	for _, r := range st.Shown {
		wdSum[localDT(r.S.Start).Day.weekday()] += r.S.Seconds
	}
	for i := 0; i < 7; i++ {
		sec := 0.0
		if wdCount[i] > 0 {
			sec = wdSum[i] / float64(wdCount[i])
		}
		st.Weekdays = append(st.Weekdays, Bar{sec, Weekdays[i], Weekdays[i][:3]})
	}
	for i, sec := range hourly(st.Shown) {
		label := ""
		if i%6 == 0 {
			label = pad2(int64(i)) + ":00"
		}
		st.Hours = append(st.Hours, Bar{sec, pad2(int64(i)) + ":00 to " + pad2(int64((i+1)%24)) + ":00", label})
	}
	days := perDay(st.Everything)
	for _, d := range days.Days {
		if !st.HasBest || days.Sum[d] > st.BestSec {
			st.HasBest, st.BestDay, st.BestSec = true, d, days.Sum[d]
		}
	}
	st.Record = st.Everything[0]
	for _, r := range st.Everything {
		st.AllTotal += r.S.Seconds
		if r.S.Seconds > st.Record.S.Seconds {
			st.Record = r
		}
	}
	st.StreakNow, st.StreakBest = streaks(st.Everything, today)
	return st
}

// Summary: the totals beside the chronometer.
type Summary struct {
	Today, Week, LastWeek float64
	Count, Streak         int
	Split                 []ByID
	WeekDays              []Bar
}

func makeSummary(rows []Row, today Day) *Summary {
	sm := &Summary{}
	var todays []Row
	for _, r := range rows {
		if r.Day == today {
			todays = append(todays, r)
			sm.Today += r.S.Seconds
		}
	}
	sm.Count = len(todays)
	sm.Split = splitBy(todays)
	monday, days := mondayOf(today), perDay(rows)
	for i := 0; i < 7; i++ {
		day := monday + Day(i)
		_, m, d := day.civil()
		sm.WeekDays = append(sm.WeekDays, Bar{days.Sum[day], Weekdays[i][:3] + " " + strconv.Itoa(d) + " " + Months[m-1][:3], Weekdays[i][:3]})
		sm.Week += days.Sum[day]
	}
	for _, r := range rows {
		if monday-7 <= r.Day && r.Day < monday {
			sm.LastWeek += r.S.Seconds
		}
	}
	sm.Streak, _ = streaks(rows, today)
	return sm
}
