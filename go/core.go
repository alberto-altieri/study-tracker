// Study Log, all-in-one edition: the three looks (Minimal, Vista and Console) in one program.
//
// This file: the constants, and the small helpers for numbers, days and local time. They follow the Python console
// edition (study_tracker_console.py) to the letter, because both must show the same thing for the same data.

package main

import (
	"math"
	"math/rand"
	"strconv"
	"strings"
	"time"
)

const (
	Version      = 6 // of the data file, shared by every edition
	KeepBackups  = 14
	LongSession  = 3 * 3600
	MaxFile      = 20 * 1024 * 1024
	DigitWeight  = 11 // how thick the strokes of the big digits are, as a percentage of their height
	MinDigitRows = 5
	MaxDigitRows = 25
)

var (
	DifficultyName   = [4]string{"", "Easy", "Medium", "Hard"}
	DifficultyFactor = [4]float64{0, 1.0, 1.3, 1.6}
	ColourNames      = []string{"Blue", "Orange", "Teal", "Ochre", "Rose", "Green", "Violet", "Red"}
	Months           = []string{"January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"}
	Weekdays         = []string{"Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"}
)

// ---- numbers ---------------------------------------------------------------------------------------------------

// halfUp rounds like JavaScript's Math.round (halves go up). A number too big for a whole number (only a data file
// edited by hand holds one) is cut to a huge one.
func halfUp(x float64) int64 {
	if x != x {
		return 0
	}
	return int64(math.Floor(math.Max(-1e18, math.Min(1e18, x)) + 0.5))
}

// fixed1 is Python's to_fixed(x, 1): one decimal, halves rounded up on the exact value of the number (0.25 -> 0.3).
// strconv rounds a tie to even, and the only ties a double can hold are the quarters, so .25 is moved up by hand.
func fixed1(x float64) string {
	switch {
	case x != x:
		return "nan"
	case math.IsInf(x, 1):
		return "inf"
	case math.IsInf(x, -1):
		return "-inf"
	}
	q := x * 4
	if x > 0 && x < 9e15 && q == math.Floor(q) && int64(q)%4 == 1 {
		return strconv.FormatFloat(x+0.05, 'f', 1, 64)
	}
	return strconv.FormatFloat(x, 'f', 1, 64)
}

// numText is 5 for 5.0 and 12.5 for 12.5.
func numText(x float64) string {
	return strings.TrimSuffix(fixed1(x), ".0")
}

func hoursText(hours float64) string { return numText(hours) + " h" }

func plural(n int64, word string) string {
	if n == 1 {
		return "1 " + word
	}
	return strconv.FormatInt(n, 10) + " " + word + "s"
}

// dur is a length of time in words: 0 min, 40 s, 25 min, 1h 05m.
func dur(sec float64) string {
	if sec < 1 {
		return "0 min"
	}
	if sec < 60 {
		return strconv.Itoa(int(sec)) + " s"
	}
	m := halfUp(sec / 60)
	if m < 60 {
		return strconv.FormatInt(m, 10) + " min"
	}
	return strconv.FormatInt(m/60, 10) + "h " + pad2(m%60) + "m"
}

func pad2(n int64) string {
	if n >= 0 && n < 10 {
		return "0" + strconv.FormatInt(n, 10)
	}
	return strconv.FormatInt(n, 10)
}

// wholeSeconds is int(seconds), kept to what fits (a timer of more than 285 million years is not a real timer).
func wholeSeconds(sec float64) int64 {
	if sec != sec {
		return 0
	}
	return int64(math.Max(-9e15, math.Min(9e15, sec)))
}

func floorDiv(a, b int64) int64 {
	q := a / b
	if a%b != 0 && (a < 0) != (b < 0) {
		q--
	}
	return q
}

func floorMod(a, b int64) int64 { return a - floorDiv(a, b)*b }

// fd is Python's // for the layout: it rounds down, where Go's / rounds towards zero.
func fd(a, b int) int { return int(floorDiv(int64(a), int64(b))) }

func clockText(seconds float64) string {
	w := wholeSeconds(seconds)
	return pad2(floorDiv(w, 3600)) + ":" + pad2(floorMod(floorDiv(w, 60), 60)) + ":" + pad2(floorMod(w, 60))
}

func daysText(days int) string {
	if days < 0 {
		return "Exam passed"
	}
	if days == 0 {
		return "Exam today"
	}
	return plural(int64(days), "day") + " left"
}

// uid is a new id: the time in base 36 and six random characters, like the web editions make them.
func uid() string {
	const base36 = "0123456789abcdefghijklmnopqrstuvwxyz"
	return strconv.FormatInt(time.Now().UnixMilli(), 36) + string([]byte{base36[rand.Intn(36)], base36[rand.Intn(36)],
		base36[rand.Intn(36)], base36[rand.Intn(36)], base36[rand.Intn(36)], base36[rand.Intn(36)]})
}

// sinCosTenths is the sine and cosine of an angle in tenths of a degree, from a few terms of the series (exact to the
// last digit in the first quarter turn), so the hand of the stopwatch looks the same on every computer.
func sinCosTenths(tenths int) (float64, float64) {
	series := func(x float64, cosine bool) float64 {
		term := x
		if cosine {
			term = 1
		}
		sum, x2 := term, x*x
		for k := 1; k < 14; k++ {
			if cosine {
				term = -term * x2 / float64((2*k-1)*(2*k))
			} else {
				term = -term * x2 / float64((2*k)*(2*k+1))
			}
			sum += term
		}
		return sum
	}
	pi := 3.14159265358979323846
	quarter, r := (tenths/900)&3, tenths%900
	x := float64(r) * 0.1 * (pi / 180.0)
	sn, cs := series(x, false), series(x, true)
	switch quarter {
	case 0:
		return sn, cs
	case 1:
		return cs, -sn
	case 2:
		return -sn, -cs
	}
	return -cs, sn
}

// ---- days ------------------------------------------------------------------------------------------------------

// Day counts days from 1 January 1970.
type Day int64

func dayFromCivil(y, m, d int64) Day {
	if m <= 2 {
		y--
	}
	era := y
	if era < 0 {
		era -= 399
	}
	era /= 400
	yoe := y - era*400
	mm := m - 3
	if m <= 2 {
		mm = m + 9
	}
	doy := (153*mm+2)/5 + d - 1
	doe := yoe*365 + yoe/4 - yoe/100 + doy
	return Day(era*146097 + doe - 719468)
}

func (z Day) civil() (y, m, d int) {
	n := int64(z) + 719468
	era := n
	if era < 0 {
		era -= 146096
	}
	era /= 146097
	doe := n - era*146097
	yoe := (doe - doe/1460 + doe/36524 - doe/146096) / 365
	doy := doe - (365*yoe + yoe/4 - yoe/100)
	mp := (5*doy + 2) / 153
	d = int(doy - (153*mp+2)/5 + 1)
	m = int(mp + 3)
	if mp >= 10 {
		m = int(mp - 9)
	}
	y = int(yoe + era*400)
	if m <= 2 {
		y++
	}
	return
}

// weekday: Monday is 0 (1 January 1970 was a Thursday).
func (z Day) weekday() int { return int(floorMod(int64(z)+3, 7)) }

func (z Day) iso() string {
	y, m, d := z.civil()
	s := strconv.Itoa(y)
	for len(s) < 4 {
		s = "0" + s
	}
	return s + "-" + pad2(int64(m)) + "-" + pad2(int64(d))
}

func mondayOf(z Day) Day { return z - Day(z.weekday()) }

// addMonths is the first day of the month n months after the month of day.
func addMonths(z Day, n int) Day {
	y, m, _ := z.civil()
	index := int64(y)*12 + int64(m) - 1 + int64(n)
	return dayFromCivil(floorDiv(index, 12), floorMod(index, 12)+1, 1)
}

func shortDay(z Day) string {
	y, m, d := z.civil()
	return strconv.Itoa(d) + " " + Months[m-1][:3] + " " + strconv.Itoa(y)
}

func dayName(z, today Day) string {
	if z == today {
		return "Today"
	}
	if z == today-1 {
		return "Yesterday"
	}
	y, m, d := z.civil()
	ty, _, _ := today.civil()
	text := Weekdays[z.weekday()] + " " + strconv.Itoa(d) + " " + Months[m-1]
	if y == ty {
		return text
	}
	return text + " " + strconv.Itoa(y)
}

func isDigits(s string) bool {
	for i := 0; i < len(s); i++ {
		if s[i] < '0' || s[i] > '9' {
			return false
		}
	}
	return s != ""
}

// parseDay reads YYYY-MM-DD (the shape is checked by the caller where it matters, as in Python). ok is false for a
// date that does not exist.
func parseDay(s string) (Day, bool) {
	if len(s) < 10 || !isDigits(s[0:4]) || !isDigits(s[5:7]) || !isDigits(s[8:10]) {
		return 0, false
	}
	y, _ := strconv.Atoi(s[0:4])
	m, _ := strconv.Atoi(s[5:7])
	d, _ := strconv.Atoi(s[8:10])
	if y < 1 || m < 1 || m > 12 || d < 1 || d > daysInMonth(y, m) {
		return 0, false
	}
	return dayFromCivil(int64(y), int64(m), int64(d)), true
}

// isDayText is re.fullmatch(r"\d{4}-\d{2}-\d{2}", s) for ASCII digits.
func isDayText(s string) bool {
	return len(s) == 10 && isDigits(s[0:4]) && s[4] == '-' && isDigits(s[5:7]) && s[7] == '-' && isDigits(s[8:10])
}

func daysInMonth(y, m int) int {
	if m == 2 {
		if y%4 == 0 && (y%100 != 0 || y%400 == 0) {
			return 29
		}
		return 28
	}
	if m == 4 || m == 6 || m == 9 || m == 11 {
		return 30
	}
	return 31
}

// ---- local time ------------------------------------------------------------------------------------------------

// Local is a moment on the calendar and the clock of this computer.
type Local struct {
	Day                  Day
	Hour, Minute, Second int
	Micro                int64
}

const (
	firstSecond = -62135596800 // 0001-01-01 00:00:00 UTC
	lastSecond  = 253402300799 // 9999-12-31 23:59:59 UTC
)

// localOfSeconds is a moment as this computer's clock shows it. A moment outside the years 1 to 9999 (only a data file
// edited by hand holds one) is shown in UTC, at the nearest end of that range, as the Python edition does.
func localOfSeconds(secs, micro int64) Local {
	if secs > -100000000000000 && secs < 100000000000000 {
		t := time.Unix(secs, 0).In(time.Local)
		if y := t.Year(); y >= 1 && y <= 9999 {
			return Local{dayFromCivil(int64(y), int64(t.Month()), int64(t.Day())), t.Hour(), t.Minute(), t.Second(), micro}
		}
	}
	if secs < firstSecond || secs > lastSecond {
		micro = 0
		if secs < 0 {
			secs = firstSecond
		} else {
			secs = lastSecond
		}
	}
	day := floorDiv(secs, 86400)
	rest := secs - day*86400
	return Local{Day(day), int(rest / 3600), int(rest / 60 % 60), int(rest % 60), micro}
}

// localDT is datetime.fromtimestamp(ms / 1000), microseconds and all.
func localDT(ms float64) Local {
	t := 0.0
	if ms == ms {
		t = ms / 1000
	}
	t = math.Max(-1e15, math.Min(1e15, t))
	whole := math.Trunc(t)
	secs := int64(whole)
	micro := int64(math.RoundToEven((t - whole) * 1e6))
	if micro >= 1000000 {
		secs, micro = secs+1, micro-1000000
	} else if micro < 0 {
		secs, micro = secs-1, micro+1000000
	}
	return localOfSeconds(secs, micro)
}

// localClock is what the clock of this computer shows at the moment u, as seconds since 1970 as if that were UTC.
func localClock(u int64) int64 {
	l := localOfSeconds(u, 0)
	return int64(l.Day)*86400 + int64(l.Hour)*3600 + int64(l.Minute)*60 + int64(l.Second)
}

// localMS is the moment (milliseconds since 1970) that a date and a time on this computer's clock mean, found by the
// steps of Python's datetime.timestamp(): of two moments with that time (when summer time ends) the first one, and a
// time that is skipped (when summer time starts) is read with the offset from before the change.
func localMS(day Day, hour, minute int) int64 {
	t := int64(day)*86400 + int64(hour)*3600 + int64(minute)*60
	a := localClock(t) - t
	u1 := t - a
	t1 := localClock(u1)
	var b int64
	if t1 == t {
		u2 := u1 - 86400
		b = localClock(u2) - u2
		if a == b {
			return u1 * 1000
		}
	} else {
		b = t1 - u1
	}
	u2 := t - b
	if localClock(u2) == t {
		return u2 * 1000
	}
	if t1 == t {
		return u1 * 1000
	}
	if u1 > u2 {
		return u1 * 1000
	}
	return u2 * 1000
}

// localNow is time.localtime(now): the clock now, the fraction of the second dropped.
func localNow(now float64) Local {
	return localOfSeconds(int64(math.Max(-1e15, math.Min(1e15, math.Floor(now)))), 0)
}

func todayOf(now float64) Day { return localNow(now).Day }

func timeOf(ms float64) string {
	l := localDT(ms)
	return pad2(int64(l.Hour)) + ":" + pad2(int64(l.Minute))
}
