// Starting and ending the console look, and what the program says in the window before and after.

package main

import (
	"bufio"
	"encoding/json"
	"fmt"
	"io"
	"net/http"
	"os"
	"strings"
	"time"
)

const (
	enterSeq = "\x1b[?1049h\x1b[?25l\x1b[?7l\x1b[0m\x1b[2J" // own screen, no cursor, no wrapping, a clean page
	leaveSeq = "\x1b[0m\x1b[?7h\x1b[?25h\x1b[?1049l"
)

type errorText string

func (e errorText) Error() string { return string(e) }

// stopWith says why the program cannot go on and ends it. A window opened by a double click would vanish unread, so
// there it waits for Enter first.
func stopWith(message string) {
	fmt.Println(message)
	if onlyWindowUser() && isTerminal(0) {
		fmt.Print("Press Enter to close this window.")
		bufio.NewReader(os.Stdin).ReadString('\n')
	}
	os.Exit(1)
}

// utf8Wanted: is the text in this window going to be shown right? Windows consoles always take Unicode; elsewhere the
// locale says (no locale at all, or C, counts as UTF-8, as it does for Python).
func utf8Wanted() bool {
	if windows {
		return true
	}
	v := os.Getenv("LC_ALL")
	if v == "" {
		v = os.Getenv("LC_CTYPE")
	}
	if v == "" {
		v = os.Getenv("LANG")
	}
	if v == "" || v == "C" || v == "POSIX" {
		return true
	}
	v = strings.ToLower(v)
	return strings.Contains(v, "utf-8") || strings.Contains(v, "utf8")
}

// ping is what a running Study Log answers at /api/ping.
type ping struct {
	App     string   `json:"app"`
	Version any      `json:"version"`
	Design  string   `json:"design"`
	Data    string   `json:"data"`
	Looks   []string `json:"looks"` // only this program says which looks it serves
}

func (p ping) serves(look string) bool { return indexOf(p.Looks, look) >= 0 }

var direct = &http.Client{Transport: &http.Transport{Proxy: nil}, Timeout: 300 * time.Millisecond}

// askPing asks whatever listens on this port whether it is a Study Log, and which.
func askPing(port int) (ping, bool) {
	var p ping
	reply, err := direct.Get(fmt.Sprintf("http://127.0.0.1:%d/api/ping", port))
	if err != nil {
		return p, false
	}
	defer reply.Body.Close()
	body, err := io.ReadAll(io.LimitReader(reply.Body, 1<<16))
	if err != nil || json.Unmarshal(body, &p) != nil || p.App != "study-log" {
		return p, false
	}
	return p, true
}

// webLookRunning: the design of a web look (of any edition) that serves this data file right now, or "". The ports
// 8765 to 8774 are asked at the same time; the whole check takes at most a third of a second.
func webLookRunning(path string) string {
	found := make(chan string, 10)
	for port := 8765; port < 8775; port++ {
		go func(port int) {
			if p, ok := askPing(port); ok && p.Data == path {
				design := p.Design
				if design == "" {
					design = "minimal"
				}
				found <- design
				return
			}
			found <- ""
		}(port)
	}
	for i := 0; i < 10; i++ {
		if design := <-found; design != "" {
			return design
		}
	}
	return ""
}

func capitalized(s string) string {
	if s == "" {
		return s
	}
	return strings.ToUpper(s[:1]) + strings.ToLower(s[1:])
}

// runConsole is the console look, in this window.
func runConsole(path, colors string, noColor, ascii bool) {
	if other := webLookRunning(path); other != "" {
		stopWith("The " + capitalized(other) + " edition of Study Log is already running on this data. Close its window " +
			"(or press Ctrl+C in it), then start this one again.")
	}
	depth := 0
	if !noColor {
		depth = detectDepth(colors)
	}
	app, err := newApp(path, depth, ascii || !utf8Wanted(), 80, 24)
	if err != nil {
		stopWith("Could not read your data: " + err.Error() + ". Nothing has been overwritten.")
	}
	term, err := openTerminal()
	if err != nil {
		stopWith(err.Error())
	}
	app.w, app.h = term.size()
	func() {
		defer term.restore() // the screen and the keyboard are given back, whatever happens
		app.run(term)
	}()
	if term.quietStop() {
		os.Exit(0) // told to stop: leave quietly, like the other editions
	}
	if t := app.model.Timer; t != nil {
		state := "paused"
		if t.StartedAt != 0 {
			state = "running"
		}
		fmt.Printf("The chronometer is still %s (%s). It keeps its time while this window is closed; start Study Log "+
			"again to continue.\n", state, clockText(app.elapsed()))
	} else {
		fmt.Println("Your data is saved in " + path)
	}
}
