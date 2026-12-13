//go:build !windows

// The terminal on Linux, macOS and the BSDs: raw keys through termios, the size through TIOCGWINSZ.

package main

import (
	"os"
	"os/signal"
	"strconv"
	"syscall"
	"time"
	"unsafe"
)

func ioctl(fd int, request uintptr, arg unsafe.Pointer) bool {
	_, _, errno := syscall.Syscall(syscall.SYS_IOCTL, uintptr(fd), request, uintptr(arg))
	return errno == 0
}

func isTerminal(fd int) bool {
	var t syscall.Termios
	return ioctl(fd, ioctlGetTermios, unsafe.Pointer(&t))
}

// Terminal is full-screen mode: its own screen, no cursor, raw keys. restore puts everything back as it was.
type Terminal struct {
	saved   syscall.Termios
	on      bool
	input   chan []byte
	signals chan os.Signal
	pending []byte
	gone    bool
	stopped os.Signal // the signal that asked the program to stop
}

func openTerminal() (*Terminal, error) {
	if !isTerminal(0) || !isTerminal(1) {
		return nil, errorText("Study Log needs a real terminal window. Start it from a command prompt, PowerShell or Terminal window.")
	}
	t := &Terminal{input: make(chan []byte, 64), signals: make(chan os.Signal, 8)}
	if !ioctl(0, ioctlGetTermios, unsafe.Pointer(&t.saved)) {
		return nil, errorText("This window is not a terminal that Study Log can draw in.")
	}
	raw := t.saved
	raw.Iflag &^= syscall.IXON | syscall.ICRNL | syscall.INLCR | syscall.IGNCR | syscall.ISTRIP | syscall.BRKINT
	raw.Lflag &^= syscall.ECHO | syscall.ICANON | syscall.ISIG | syscall.IEXTEN
	raw.Cc[syscall.VMIN] = 1
	raw.Cc[syscall.VTIME] = 0
	ioctl(0, ioctlSetTermiosDrain, unsafe.Pointer(&raw))
	signal.Notify(t.signals, syscall.SIGWINCH, syscall.SIGTERM, syscall.SIGHUP, syscall.SIGINT)
	signal.Ignore(syscall.SIGPIPE)
	t.on = true
	go func() { // the keyboard: read in the background, so that waiting for keys can end at any moment
		for {
			buf := make([]byte, 4096)
			n, err := os.Stdin.Read(buf)
			if n > 0 {
				t.input <- buf[:n]
			}
			if err != nil {
				close(t.input)
				return
			}
		}
	}()
	t.write(enterSeq)
	return t, nil
}

func (t *Terminal) restore() {
	if !t.on {
		return
	}
	t.on = false
	t.write(leaveSeq)
	flushInput()
	ioctl(0, ioctlSetTermiosDrain, unsafe.Pointer(&t.saved))
	signal.Stop(t.signals)
}

func (t *Terminal) write(s string) {
	if _, err := os.Stdout.WriteString(s); err != nil {
		t.gone = true // the terminal went away
	}
}

func (t *Terminal) size() (int, int) {
	var ws struct{ Row, Col, X, Y uint16 }
	c, r := 0, 0
	if ioctl(1, syscall.TIOCGWINSZ, unsafe.Pointer(&ws)) && ws.Col > 0 && ws.Row > 0 {
		c, r = int(ws.Col), int(ws.Row)
	}
	if v, err := strconv.Atoi(os.Getenv("COLUMNS")); c <= 0 && err == nil && v > 0 {
		c = v
	}
	if v, err := strconv.Atoi(os.Getenv("LINES")); r <= 0 && err == nil && v > 0 {
		r = v
	}
	if c <= 0 {
		c = 80
	}
	if r <= 0 {
		r = 24
	}
	return c, r
}

// keys waits up to wait for keys. stop is true when the program was told to stop (or the terminal went away).
func (t *Terminal) keys(wait time.Duration) (keys []string, stop bool) {
	if t.gone {
		return nil, true
	}
	timer := time.NewTimer(wait)
	defer timer.Stop()
	select {
	case chunk, ok := <-t.input:
		if !ok {
			return []string{"ctrl-c"}, false // the terminal went away
		}
		t.pending = append(t.pending, chunk...)
	case s := <-t.signals:
		if s == syscall.SIGWINCH {
			return nil, false // the caller looks at the size
		}
		t.stopped = s
		return nil, true
	case <-timer.C:
		return nil, false
	}
	keys, t.pending = parseKeys(t.pending, false)
	if len(t.pending) > 0 { // a lone Escape, or a key sequence that is still arriving: give it a moment
		select {
		case chunk, ok := <-t.input:
			if ok {
				t.pending = append(t.pending, chunk...)
			}
		case <-time.After(40 * time.Millisecond):
		}
		more, _ := parseKeys(t.pending, true)
		keys, t.pending = append(keys, more...), nil
	}
	return keys, false
}

// quietStop: a signal like SIGTERM or SIGHUP ends the program without a word (Ctrl+C, SIGINT, still says goodbye).
func (t *Terminal) quietStop() bool {
	return t.stopped == syscall.SIGTERM || t.stopped == syscall.SIGHUP
}

func (t *Terminal) title(text string) { t.write("\x1b]0;" + clean(text) + "\a") }

// onlyWindowUser: is this program alone in its console window? Only Windows closes a window when a program ends.
func onlyWindowUser() bool { return false }
