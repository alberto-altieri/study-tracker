// Study Log, all three looks in one program: Minimal and Vista (a page in your browser, served by this program) and
// Console (drawn in the terminal window). They all keep the same data file, the one the Python and C editions use.
//
//	study_log                    asks which look
//	study_log --look vista       starts that look
//	study_log --help             all the options

package main

import (
	"bufio"
	"fmt"
	"os"
	"path/filepath"
	"strconv"
	"strings"
)

// hookMain is the test hook (hook.go, built only with -tags studylogtest).
var hookMain func(path string) int

type options struct {
	look, data, colors        string
	port                      int
	noBrowser, noColor, ascii bool
}

func programName() string {
	if len(os.Args) == 0 {
		return "study_log"
	}
	return filepath.Base(os.Args[0])
}

func usage() string {
	return "usage: " + programName() + " [-h] [--look {minimal,vista,console}] [--data DATA] [--port PORT] [--no-browser]\n" +
		"       [--colors {auto,24,256,16,0}] [--no-color] [--ascii]\n"
}

const helpText = `
Offline study chronometer with statistics and an exam planner, in three looks.

options:
  -h, --help            show this help message and exit
  --look {minimal,vista,console}
                        minimal or vista: a page in your browser; console: drawn in this window
                        (without --look, a short menu asks)
  --data DATA           where to keep your data (default: study_data.json next to this program)

for minimal and vista:
  --port PORT           the first port to try (default: 8765)
  --no-browser          do not open the browser

for console:
  --colors {auto,24,256,16,0}
                        how many colours your terminal can show (default: detect)
  --no-color            no colours, only bold, underline and reverse video
  --ascii               draw with plain ASCII characters only
`

// badUsage ends the program the way argparse does: the usage, what was wrong, exit code 2.
func badUsage(what string) {
	fmt.Fprint(os.Stderr, usage())
	fmt.Fprintf(os.Stderr, "%s: error: %s\n", programName(), what)
	os.Exit(2)
}

var longOptions = []string{"--help", "--look", "--data", "--port", "--no-browser", "--colors", "--no-color", "--ascii"}

// longOption: which option text stands for. Like argparse, a unique abbreviation works.
func longOption(text string) string {
	var hits []string
	for _, name := range longOptions {
		if text == name {
			return name
		}
		if len(text) >= 3 && strings.HasPrefix(name, text) {
			hits = append(hits, name)
		}
	}
	if len(hits) > 1 {
		badUsage("ambiguous option: " + text + " could match " + strings.Join(hits, ", "))
	}
	if len(hits) == 1 {
		return hits[0]
	}
	return ""
}

func choose(name, value string, choices ...string) string {
	if indexOf(choices, value) < 0 {
		quoted := make([]string, len(choices))
		for i, c := range choices {
			quoted[i] = "'" + c + "'"
		}
		badUsage("argument " + name + ": invalid choice: '" + value + "' (choose from " + strings.Join(quoted, ", ") + ")")
	}
	return value
}

func parseOptions(args []string) options {
	o := options{colors: "auto", port: 8765}
	var extra []string
	for i := 0; i < len(args); i++ {
		arg := args[i]
		if arg == "-h" {
			fmt.Print(usage() + helpText)
			os.Exit(0)
		}
		if arg == "--" { // what follows is not an option: there is nothing it could be
			extra = append(extra, args[i+1:]...)
			break
		}
		if !strings.HasPrefix(arg, "--") {
			extra = append(extra, arg)
			continue
		}
		text, value, hasValue := strings.Cut(arg, "=")
		name := longOption(text)
		switch name {
		case "":
			extra = append(extra, arg)
			continue
		case "--help":
			fmt.Print(usage() + helpText)
			os.Exit(0)
		case "--no-browser", "--no-color", "--ascii":
			if hasValue {
				badUsage("argument " + name + ": ignored explicit argument '" + value + "'")
			}
			o.noBrowser = o.noBrowser || name == "--no-browser"
			o.noColor = o.noColor || name == "--no-color"
			o.ascii = o.ascii || name == "--ascii"
			continue
		}
		if !hasValue {
			if i+1 >= len(args) || (strings.HasPrefix(args[i+1], "-") && args[i+1] != "-") {
				badUsage("argument " + name + ": expected one argument")
			}
			i++
			value = args[i]
		}
		switch name {
		case "--look":
			o.look = choose(name, value, "minimal", "vista", "console")
		case "--data":
			o.data = value
		case "--colors":
			o.colors = choose(name, value, "auto", "24", "256", "16", "0")
		case "--port":
			port, err := strconv.Atoi(strings.TrimSpace(value))
			if err != nil {
				badUsage("argument --port: invalid port_number value: '" + value + "'")
			}
			if port < 1 || port > 65535 {
				badUsage("argument --port: a port is a number from 1 to 65535")
			}
			o.port = port
		}
	}
	if len(extra) > 0 {
		badUsage("unrecognized arguments: " + strings.Join(extra, " "))
	}
	return o
}

// askLook is the menu shown when no look was given.
func askLook() string {
	if !isTerminal(0) {
		return "minimal" // no window to type in (and none to draw in): the page in the browser
	}
	fmt.Println("Study Log: which look?")
	fmt.Println()
	fmt.Println("  1  Minimal   a page in your browser")
	fmt.Println("  2  Vista     a page in your browser, in glass and chrome")
	fmt.Println("  3  Console   right here in this window")
	fmt.Println()
	in := bufio.NewReader(os.Stdin)
	for {
		fmt.Print("Type 1, 2 or 3 and press Enter (Enter alone: 3): ")
		line, err := in.ReadString('\n')
		switch strings.ToLower(strings.TrimSpace(line)) {
		case "1", "minimal", "m":
			return "minimal"
		case "2", "vista", "v":
			return "vista"
		case "3", "console", "c":
			return "console"
		case "":
			if err != nil { // the input ended (Ctrl+D, Ctrl+Z): nothing was chosen
				fmt.Println()
				os.Exit(0)
			}
			return "console"
		}
		if err != nil {
			fmt.Println()
			os.Exit(0)
		}
	}
}

// defaultData is study_data.json in the folder of this program, like the other editions keep it next to themselves.
func defaultData() string {
	exe, err := os.Executable()
	if err == nil {
		if real, err := filepath.EvalSymlinks(exe); err == nil {
			exe = real
		}
		return filepath.Join(filepath.Dir(exe), "study_data.json")
	}
	return "study_data.json"
}

func main() {
	o := parseOptions(os.Args[1:])
	path := o.data
	if path == "" {
		path = defaultData()
	}
	path = resolvePath(path)
	if hookMain != nil && os.Getenv("STUDY_LOG_TEST") != "" {
		os.Exit(hookMain(path))
	}
	look := o.look
	if look == "" {
		look = askLook()
	}
	if look == "console" {
		runConsole(path, o.colors, o.noColor, o.ascii)
		return
	}
	runWeb(path, look, o.port, !o.noBrowser)
}
