// ════════════════════════════════════════════════════════════════════
//
//	🏷 한일특장 라벨 발행기 (Windows) — hanil-label.exe
//
// ════════════════════════════════════════════════════════════════════
//
//	현장 키오스크(바코드 리더기 달린 PC)에서 **라벨만** 뽑는 프로그램.
//	작업이 끝나면 품번을 리더기로 찍거나 찾아서 담고, 바코드 프린터나 레이저 프린터로 뽑는다.
//
//	⭐ 라벨을 그리는 코드는 **포털의 것(/kiosk/label)을 그대로** 쓴다.
//	  이 프로그램이 라벨을 따로 그리면 사무실 라벨과 현장 라벨이 곧 달라진다.
//	  로트·고유번호·QR 도 포털이 매기므로 사무실에서 뽑은 것과 한 줄로 이어진다.
//
//	⭐ 이 프로그램이 하는 일
//	  ① 포털 주소를 스스로 고른다(사내 주소 먼저, 안 되면 도메인)
//	  ② 이 PC 안에 작은 **관문**(127.0.0.1)을 열고, 그 관문으로 포털에 붙는다.
//	     관문은 **라벨 화면과 로그인에 필요한 길만** 통과시킨다 — 누가 어느 계정으로
//	     로그인하든 이 창에서는 급여·회계 같은 다른 메뉴로 갈 수 없다.
//	  ③ Edge(없으면 Chrome)를 주소창 없는 창으로 띄운다.
//	     인쇄는 «인쇄 창에서 프린터 고르기» 또는 «기본 프린터로 바로» 중 하나(설정 파일).
//
//	⚠ 바깥 꾸러미를 하나도 안 쓴다(go 표준 것만).
package main

import (
	"crypto/tls"
	"encoding/json"
	"fmt"
	"io"
	"net"
	"net/http"
	"os"
	"os/exec"
	"path/filepath"
	"runtime"
	"strconv"
	"strings"
	"sync"
	"time"
)

const VERSION = "2.17.1"

// 바탕화면·시작 메뉴 아이콘 이름
const shortcutName = "한일 라벨 발행기"

// 가장 먼저 열 화면 — 가운데 검색창 하나인 «간편 발행» 화면(page.html)
const startPath = "/label"

// 포털의 키오스크 라벨 화면 — 라벨을 그리고 인쇄하는 곳(간편 화면이 숨겨 두고 쓴다)
const portalLabel = "/kiosk/label"

// ⭐ 2026-12-07 — 포털이 키오스크 라벨 화면(/kiosk/label)을 사무실 라벨 화면(/labels)으로 돌려보내기 시작했다
//
//	(사용자 화면: 「포털이 라벨 화면 대신 /labels (으)로 보냄」 — 라벨 화면·미리보기가 안 나옴).
//	두 주소 모두 «라벨 화면»으로 받는다. 쓰기(설정 바꾸기)는 여전히 막는다.
const officeLabel = "/labels"

func isLabelPage(p string) bool { return p == portalLabel || p == officeLabel }

// ⚠ 차례가 뜻이 있다: 사내 주소를 먼저 본다(더 빠르고, 바깥 인터넷이 끊겨도 된다).
//
//	⭐ 사용자 「외부에서 할 일이 없으니 192.168.1.30 접속 포트 고정」 — 사내 서버 하나만 본다
var defaultURLs = []string{
	"http://192.168.1.30:8820",
}

type Conf struct {
	URLs       []string
	Browser    string
	Print      string //  "dialog"(인쇄 창) · "silent"(기본 프린터로 바로)
	Fullscreen bool
	Port       int
	Width      int
	Height     int
	Probe      int
	User       string //  자동 로그인 계정(설정 파일로 넣을 때)
	Password   string //  ⚠ 읽자마자 암호화해 옮기고 설정 파일에서는 지운다
	Shortcut   bool   //  바탕화면·시작 메뉴 아이콘을 만들까(기본 켜짐)
	Autostart  bool   //  윈도우가 켜지면 저절로 띄울까(v2.8.0~ 기본 켜짐)
	//  🔄 자동 업데이트(update.go) — 끄려면 AUTOUPDATE=0
	AutoUpdate bool
	UpdateURL  string
	//  🌙 화면보호기 — 아무도 안 쓰면 몇 분 뒤에 띄울까(0 이면 끔)
	Saver int
}

var conf = Conf{Print: "dialog", Port: 18830, Width: 1280, Height: 900, Probe: 3, Shortcut: true, Autostart: true, AutoUpdate: true, Saver: 5}

const iniName = "hanil-label.ini"

// 🌙 화면보호기 로고 — 프로그램 옆에 logo.png(또는 .jpg·.svg)를 두면 그 그림이 떠다닌다
var logoDir = "."

func main() {
	exeDir, exePath := ".", ""
	if p, err := os.Executable(); err == nil {
		if r, err2 := filepath.EvalSymlinks(p); err2 == nil {
			p = r
		}
		exeDir, exePath = filepath.Dir(p), p
	}
	openLog()
	//  📦 어디서 누르든 한 자리(%LOCALAPPDATA%\HanilLabel\app)의 판으로 모은다 — 새 판이면 설치까지
	if selfInstall(exePath) {
		return
	}
	conf.URLs = append([]string{}, defaultURLs...)
	logoDir = exeDir
	ini := filepath.Join(exeDir, iniName)
	if _, err := os.Stat(ini); os.IsNotExist(err) {
		_ = os.WriteFile(ini, []byte(strings.ReplaceAll(SAMPLE_INI, "\n", "\r\n")), 0o644)
	}
	migrateAutostart(ini)
	readIni(ini)
	readArgs()
	//  🔑 설정 파일로 계정을 넣었으면 암호화해 옮기고 파일에서는 비밀번호를 지운다
	if conf.User != "" && conf.Password != "" {
		if err := saveAccount(conf.User, conf.Password); err == nil {
			logf("설정 파일의 계정(%s)을 저장했습니다", conf.User)
		}
		scrubIniPassword(ini)
		conf.Password = ""
	}

	//  🖥 바탕화면 아이콘 — 창을 띄우는 것과 따로 돈다(늦어도 창이 먼저 뜬다)
	iconDone := make(chan struct{})
	go func() {
		defer close(iconDone)
		if exePath != "" {
			//  ⚠ 아이콘을 끄셨어도(SHORTCUT=0) 「저절로 띄우기」는 따로 챙긴다
			ensureShortcuts(exePath, conf.Shortcut, conf.Autostart)
		}
	}()
	defer func() {
		select {
		case <-iconDone:
		case <-time.After(15 * time.Second):
		}
	}()

	logf("시작 v%s · %s · %s", VERSION, exePath, runtime.GOOS)

	//  ⚠ 이미 켜져 있으면(관문이 살아 있으면) 창만 하나 더 띄우고 끝낸다.
	//    ⚠ 단 **예전 판**이 떠 있으면 그것을 내리고 새 판으로 연다(안 그러면 고친 것이 안 먹는다).
	killOld := false
	if v, ok := runningVersion(conf.Port); ok {
		if v == VERSION {
			//  🪟 독자 창으로 떠 있으면 그 창을 앞으로 부르고 끝(새 창을 또 만들지 않는다)
			if askFocus(conf.Port) {
				logf("이미 떠 있는 창을 앞으로 불렀습니다")
				return
			}
			//  ⚠⚠ 창을 닫아도 Edge 가 뒤에 남아(시작 부스트·백그라운드 실행) 이 프로그램도 살아 있다.
			//    그 남은 Edge 에 새 창을 부탁하면 **제목줄 없는 빈 창**이 뜬다(현장 신고: 껐다 켜면 늘 빈 창).
			//    → 이 프로그램 자리의 Edge 를 내리고, 창 자리 기억을 지운 뒤 새로 띄운다.
			//    (키오스크는 창 하나만 쓴다 — 열려 있던 창이 있었다면 새 창으로 바뀔 뿐이다)
			logf("이미 켜져 있음 — 남은 Edge 를 내리고 새 창: %s", cleanupStale(profileDir(), os.Getpid(), false))
			fixPrefs()
			if err := openApp(local(conf.Port) + startPath); err != nil {
				msgBox("한일 라벨 발행기", "Edge 나 Chrome 을 찾지 못했습니다.\n"+err.Error())
			}
			return
		}
		logf("예전 판(%s)이 떠 있음 — 내리고 새로 연다", v)
		killOld = true
	}
	//  🔄 지난번에 받아 둔 새 판이 있으면 **창을 띄우기 전에** 그 판으로 바꾼다(사용자 「실행시마다 자동으로 업그레이드」)
	//    새 판이 떠 있는 예전 판을 내리고 설치한 뒤 다시 뜬다 — 이 실행은 여기서 끝.
	if applyPendingAtStart() {
		return
	}
	//  🧹 빈 창의 원인들을 치운다 — 남은 Edge, 예전 판, 창 자리 기억(전체 화면으로 굳은 것)
	logf("치우기: %s", cleanupStale(profileDir(), os.Getpid(), killOld))
	fixPrefs()
	for i := 0; i < 20 && killOld; i++ {
		if _, ok := runningVersion(conf.Port); !ok {
			break
		}
		time.Sleep(250 * time.Millisecond)
	}

	ln, err := net.Listen("tcp", "127.0.0.1:"+strconv.Itoa(conf.Port))
	if err != nil {
		msgBox("한일 라벨 발행기", "이 PC 의 "+strconv.Itoa(conf.Port)+" 번 문을 다른 프로그램이 쓰고 있습니다.\n"+
			iniName+" 의 PORT 를 다른 숫자로 바꿔 주세요.")
		return
	}
	gw := newGateway()
	gw.pickUpstream()
	gw.mu.Lock()
	logf("포털 주소: %v", gw.tried)
	gw.mu.Unlock()
	go func() { _ = (&http.Server{Handler: gw}).Serve(ln) }()
	go autoUpdateLoop()

	//  🪟 먼저 **독자 창**으로 — 창을 닫으면 이 프로그램도 끝난다
	if err := runWindow(local(conf.Port) + startPath); err == nil {
		return
	} else {
		logf("독자 창을 못 띄움 — 브라우저 창으로 띄웁니다: %v", err)
	}
	cmd, err := launchWatched(local(conf.Port) + startPath)
	if err != nil {
		logf("브라우저 못 띄움: %v", err)
		msgBox("한일 라벨 발행기", "Edge 나 Chrome 을 찾지 못했습니다.\n"+
			"Microsoft Edge 또는 Google Chrome 을 설치한 뒤 다시 실행해 주세요.")
		return
	}
	//  ⭐ 창이 닫히면 관문도 닫는다(이 PC 에 쓸데없이 남지 않게)
	started := time.Now()
	_ = cmd.Wait()
	logf("브라우저 끝남 (%s)", time.Since(started).Round(time.Second))
	if time.Since(started) < 5*time.Second {
		//  ⚠ 브라우저가 곧바로 끝났다 = 이미 떠 있던 같은 자리(프로필)의 창에 일을 넘긴 것이다.
		//    그 창은 여전히 이 관문을 쓴다 → 창을 쓰는 동안(마지막 요청 뒤 10분) 더 버틴다.
		for time.Since(gw.lastSeen()) < 10*time.Minute {
			time.Sleep(30 * time.Second)
		}
	}
}

func local(port int) string { return "http://127.0.0.1:" + strconv.Itoa(port) }

func askFocus(port int) bool {
	cl := &http.Client{Timeout: 1500 * time.Millisecond}
	r, err := cl.Get(local(port) + focusPath)
	if err != nil {
		return false
	}
	defer r.Body.Close()
	b, _ := io.ReadAll(io.LimitReader(r.Body, 16))
	return r.StatusCode == http.StatusOK && strings.TrimSpace(string(b)) == "ok"
}

// 떠 있는 관문의 판 번호("hanil-label 1.2.2" 의 뒤)
func runningVersion(port int) (string, bool) {
	cl := &http.Client{Timeout: 800 * time.Millisecond}
	r, err := cl.Get(local(port) + pingPath)
	if err != nil {
		return "", false
	}
	defer r.Body.Close()
	b, _ := io.ReadAll(io.LimitReader(r.Body, 64))
	s := string(b)
	if !strings.HasPrefix(s, "hanil-label") {
		return "", false
	}
	return strings.TrimSpace(strings.TrimPrefix(s, "hanil-label")), true
}

// ── 창 자리 기억 지우기 ─────────────────────────────────────
//
//	⚠⚠ 예전 판은 포털 라벨 화면을 창 전체로 열었고, 그 화면은 처음 누를 때 **전체 화면**을 켠다.
//	  Edge 는 앱 창의 자리·크기를 기억해 두었다가 다음에 그대로 여는데, 전체 화면으로 굳은 자리를
//	  되살리면 **제목줄 없는 빈 창**이 뜬다. 켤 때마다 그 기억을 지운다(창은 늘 최대화로 열린다).
func fixPrefs() {
	p := filepath.Join(profileDir(), "Default", "Preferences")
	b, err := os.ReadFile(p)
	if err != nil {
		return
	}
	var m map[string]any
	if json.Unmarshal(b, &m) != nil {
		return
	}
	br, _ := m["browser"].(map[string]any)
	if br == nil {
		br = map[string]any{}
	}
	changed := false
	//  ⚠ 강제로 내린 뒤에는 «비정상 종료» 로 적혀 복구 창이 뜰 수 있다 → 정상 종료로 적어 둔다
	if pr, _ := m["profile"].(map[string]any); pr != nil {
		if pr["exit_type"] != "Normal" || pr["exited_cleanly"] != true {
			pr["exit_type"], pr["exited_cleanly"] = "Normal", true
			changed = true
		}
	}
	for _, k := range []string{"app_window_placement", "window_placement"} {
		if _, ok := br[k]; ok {
			delete(br, k)
			changed = true
		}
	}
	if !changed {
		return
	}
	if nb, err := json.Marshal(m); err == nil {
		if os.WriteFile(p, nb, 0o644) == nil {
			logf("창 자리 기억을 지웠습니다")
		}
	}
}

// ── 기록 ────────────────────────────────────────────────────
//
//	%LOCALAPPDATA%\HanilLabel\hanil-label.log — 현장에서 «안 돼요» 할 때 이 파일을 받아 본다.
var logFile *os.File
var logMu sync.Mutex

func openLog() {
	_ = os.MkdirAll(profileDir(), 0o755)
	p := filepath.Join(profileDir(), "hanil-label.log")
	if fi, err := os.Stat(p); err == nil && fi.Size() > 1<<20 {
		_ = os.Rename(p, p+".old")
	}
	f, err := os.OpenFile(p, os.O_CREATE|os.O_APPEND|os.O_WRONLY, 0o644)
	if err == nil {
		logFile = f
	}
}

func logf(format string, a ...any) {
	logMu.Lock()
	defer logMu.Unlock()
	if logFile == nil {
		return
	}
	fmt.Fprintf(logFile, "%s  %s\r\n", time.Now().Format("2006-01-02 15:04:05"), fmt.Sprintf(format, a...))
}

// ── 주소 고르기 ────────────────────────────────────────────
//
//	⚠ «포트가 열렸나» 만 보면 안 된다 — 실제로 HTTP 로 물어보고 **답이 오는지**까지 본다.
func pick(urls []string) (string, []string) {
	tried := []string{}
	for _, u := range urls {
		u = strings.TrimRight(strings.TrimSpace(u), "/")
		if u == "" {
			continue
		}
		ok, why := probe(u, conf.Probe)
		tried = append(tried, u+"  →  "+why)
		if ok {
			return u, tried
		}
	}
	return "", tried
}

func probe(u string, sec int) (bool, string) {
	//  ⭐ 사내 주소는 1초면 넉넉하다 — 회사 밖에서 켤 때마다 몇 초씩 헛기다리지 않게
	lanWait := time.Duration(sec) * time.Second
	if isLAN(u) && lanWait > time.Second {
		lanWait = time.Second
	}
	if h := hostPort(u); h != "" {
		c, err := net.DialTimeout("tcp", h, lanWait)
		if err != nil {
			return false, "닿지 않습니다"
		}
		c.Close()
	}
	cl := &http.Client{
		Timeout:       time.Duration(sec+2) * time.Second,
		Transport:     &http.Transport{TLSClientConfig: &tls.Config{InsecureSkipVerify: isLAN(u)}},
		CheckRedirect: func(*http.Request, []*http.Request) error { return http.ErrUseLastResponse },
	}
	r, err := cl.Get(u + "/")
	if err != nil {
		return false, "답이 없습니다"
	}
	defer r.Body.Close()
	io.Copy(io.Discard, io.LimitReader(r.Body, 4096))
	if r.StatusCode >= 500 {
		return false, "서버가 오류를 냅니다 (" + strconv.Itoa(r.StatusCode) + ")"
	}
	return true, "좋습니다 (" + strconv.Itoa(r.StatusCode) + ")"
}

func hostPort(u string) string {
	s := u
	https := strings.HasPrefix(s, "https://")
	s = strings.TrimPrefix(strings.TrimPrefix(s, "http://"), "https://")
	if i := strings.IndexAny(s, "/?"); i >= 0 {
		s = s[:i]
	}
	if s == "" {
		return ""
	}
	if !strings.Contains(s, ":") {
		if https {
			return s + ":443"
		}
		return s + ":80"
	}
	return s
}

func isLAN(u string) bool {
	h := hostPort(u)
	if i := strings.LastIndex(h, ":"); i > 0 {
		h = h[:i]
	}
	if strings.HasPrefix(h, "192.168.") || strings.HasPrefix(h, "10.") || strings.HasPrefix(h, "127.") {
		return true
	}
	if strings.HasPrefix(h, "172.") {
		if p := strings.Split(h, "."); len(p) > 1 {
			if n, err := strconv.Atoi(p[1]); err == nil && n >= 16 && n <= 31 {
				return true
			}
		}
	}
	return false
}

// ── 브라우저 띄우기 ────────────────────────────────────────
func browserArgs(url string) []string {
	args := []string{
		"--app=" + url,
		//  ⚠ 이 프로그램만의 자리 — 직원이 쓰는 Edge 와 로그인·설정이 섞이지 않는다
		"--user-data-dir=" + browserProfile(),
		"--no-first-run", "--no-default-browser-check",
		"--disable-session-crashed-bubble", "--overscroll-history-navigation=0",
		"--disable-features=Translate", "--disable-background-mode",
	}
	if conf.Fullscreen {
		args = append(args, "--kiosk", "--start-fullscreen", "--disable-pinch")
	} else {
		args = append(args, "--window-size="+strconv.Itoa(conf.Width)+","+strconv.Itoa(conf.Height),
			"--start-maximized")
	}
	//  🖨 «기본 프린터로 바로» — 인쇄 창 없이 곧바로 나간다(바코드 프린터를 기본으로 두는 자리)
	if conf.Print == "silent" {
		args = append(args, "--kiosk-printing")
	}
	return args
}

func launch(url string) (*exec.Cmd, error) {
	exe := conf.Browser
	if exe == "" {
		exe = findBrowser()
	}
	if exe == "" {
		return nil, fmt.Errorf("브라우저를 못 찾았습니다")
	}
	c := exec.Command(exe, browserArgs(url)...)
	//  ⚠⚠ 브라우저에는 «숨겨서 띄우기»(hideWindow)를 걸지 않는다. 그 표시가 넘어가면 Edge 가
	//    창을 되살릴 때 **제목줄 없는 빈 창**으로 굳는 일이 있다(현장: 껐다 켜면 늘 빈 창).
	//    Edge 는 원래 창이 있는 프로그램이라 검은 명령창도 뜨지 않는다.
	if err := c.Start(); err != nil {
		return nil, err
	}
	return c, nil
}

func openApp(url string) error {
	c, err := launchWatched(url)
	if err != nil {
		return err
	}
	go c.Wait()
	return nil
}

// ── 창이 제대로 그려졌나 지켜보기 ───────────────────────────
//
//	⭐ 화면(간편 화면·로그인·상세·안내)은 그려지면 관문에 «살아 있음» 을 알린다(/__label/alive).
//	  띄운 뒤 15초 안에 그 소식이 없으면 **빈 창**이다 → 이 프로그램 자리의 Edge 를 내리고
//	  창 자리 기억을 지운 뒤 한 번 더 띄운다. 원인이 무엇이든 사람이 손대지 않아도 되게.
func launchWatched(url string) (*exec.Cmd, error) {
	since := time.Now()
	c, err := launch(url)
	if err != nil {
		return nil, err
	}
	if waitAlive(conf.Port, since, 15*time.Second) {
		logf("화면이 떴습니다")
		return c, nil
	}
	logf("15초 안에 화면이 안 그려짐(빈 창) — Edge 를 내리고 다시 띄웁니다: %s", cleanupStale(profileDir(), os.Getpid(), false))
	fixPrefs()
	since = time.Now()
	c2, err := launch(url)
	if err != nil {
		return c, nil
	}
	if waitAlive(conf.Port, since, 20*time.Second) {
		logf("다시 띄워서 화면이 떴습니다")
		return c2, nil
	}
	//  ⚠ 남은 Edge 를 못 내렸을 수 있다(PowerShell 이 막힌 PC 등) → 새 창이 또 그 Edge 에 넘어간다.
	//    마지막 수: **따로 떨어진 새 자리(프로필)**로 띄운다 — 넘길 곳이 없으니 반드시 새로 뜬다.
	//    (로그인은 한 번 더 해야 한다)
	altProfile = !altProfile
	logf("다시 띄워도 화면 소식이 없음 — 다른 자리(%s)로 띄웁니다", browserProfile())
	since = time.Now()
	c3, err := launch(url)
	if err != nil {
		return c2, nil
	}
	if waitAlive(conf.Port, since, 20*time.Second) {
		logf("다른 자리로 띄워서 화면이 떴습니다")
	} else {
		logf("그래도 화면 소식이 없음")
	}
	return c3, nil
}

// 브라우저 자리(프로필) — 평소에는 HanilLabel, 빈 창이 굳었을 때만 HanilLabel\Edge2
var altProfile = false

func browserProfile() string {
	if altProfile {
		return filepath.Join(profileDir(), "Edge2")
	}
	return profileDir()
}

func waitAlive(port int, since time.Time, max time.Duration) bool {
	cl := &http.Client{Timeout: 2 * time.Second}
	end := time.Now().Add(max)
	for time.Now().Before(end) {
		if r, err := cl.Get(local(port) + statePath); err == nil {
			b, _ := io.ReadAll(io.LimitReader(r.Body, 64))
			r.Body.Close()
			if ms, err := strconv.ParseInt(strings.TrimSpace(string(b)), 10, 64); err == nil && ms >= since.UnixMilli() {
				return true
			}
		}
		time.Sleep(500 * time.Millisecond)
	}
	return false
}

func profileDir() string {
	base := os.Getenv("LOCALAPPDATA")
	if base == "" {
		base = os.TempDir()
	}
	return filepath.Join(base, "HanilLabel")
}

func findBrowser() string {
	if runtime.GOOS == "windows" {
		cands := []string{
			`C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe`,
			`C:\Program Files\Microsoft\Edge\Application\msedge.exe`,
			`C:\Program Files\Google\Chrome\Application\chrome.exe`,
			`C:\Program Files (x86)\Google\Chrome\Application\chrome.exe`,
		}
		if la := os.Getenv("LOCALAPPDATA"); la != "" {
			cands = append(cands, filepath.Join(la, `Google\Chrome\Application\chrome.exe`))
		}
		for _, p := range cands {
			if fi, err := os.Stat(p); err == nil && !fi.IsDir() {
				return p
			}
		}
		for _, n := range []string{"msedge.exe", "chrome.exe"} {
			if p, err := exec.LookPath(n); err == nil {
				return p
			}
		}
		return ""
	}
	//  여기(리눅스)에서는 시험용으로 크로미움을 쓴다
	for _, n := range []string{"chromium", "google-chrome", "chromium-browser"} {
		if p, err := exec.LookPath(n); err == nil {
			return p
		}
	}
	if fi, err := os.Stat("/opt/pw-browsers/chromium"); err == nil && !fi.IsDir() {
		return "/opt/pw-browsers/chromium"
	}
	return ""
}

// ── 설정 ───────────────────────────────────────────────────
func readIni(p string) {
	b, err := os.ReadFile(p)
	if err != nil {
		return
	}
	s := strings.TrimPrefix(string(b), "\ufeff") //  메모장이 붙이는 BOM
	first := true
	for _, ln := range strings.Split(s, "\n") {
		ln = strings.TrimSpace(ln)
		if ln == "" || strings.HasPrefix(ln, "#") || strings.HasPrefix(ln, ";") {
			continue
		}
		i := strings.Index(ln, "=")
		if i < 0 {
			continue
		}
		k := strings.ToUpper(strings.TrimSpace(ln[:i]))
		v := strings.TrimSpace(ln[i+1:])
		if k == "URL" || k == "URLS" {
			//  ⚠ 적어 주셨으면 **그것이 먼저**다(기본 주소를 덮는다)
			if first {
				conf.URLs = nil
				first = false
			}
			addURLs(v)
			continue
		}
		setConf(k, v)
	}
}

func readArgs() {
	for _, a := range os.Args[1:] {
		a = strings.TrimPrefix(a, "--")
		i := strings.Index(a, "=")
		if i < 0 {
			continue
		}
		k := strings.ToUpper(strings.ReplaceAll(a[:i], "-", "_"))
		v := a[i+1:]
		if k == "URL" || k == "URLS" {
			conf.URLs = nil
			addURLs(v)
			continue
		}
		setConf(k, v)
	}
}

func addURLs(v string) {
	for _, one := range strings.Split(v, ",") {
		if s := strings.TrimSpace(one); s != "" {
			conf.URLs = append(conf.URLs, s)
		}
	}
}

func yes(v string) bool {
	switch strings.ToLower(strings.TrimSpace(v)) {
	case "1", "y", "yes", "on", "true", "예":
		return true
	}
	return false
}

func setConf(k, v string) {
	switch k {
	case "BROWSER":
		conf.Browser = v
	case "PRINT":
		switch strings.ToLower(v) {
		case "silent", "바로":
			conf.Print = "silent"
		default:
			conf.Print = "dialog"
		}
	case "USER", "ID":
		conf.User = v
	case "PASSWORD", "PW":
		conf.Password = v
	case "SHORTCUT", "DESKTOP_ICON":
		conf.Shortcut = yes(v)
	case "AUTOSTART":
		conf.Autostart = yes(v)
	case "AUTOUPDATE":
		conf.AutoUpdate = yes(v)
	case "SCREENSAVER", "SAVER":
		if n, err := strconv.Atoi(v); err == nil && n >= 0 && n <= 240 {
			conf.Saver = n
		}
	case "UPDATEURL":
		conf.UpdateURL = v
	case "FULLSCREEN", "KIOSK":
		conf.Fullscreen = yes(v)
	case "PORT":
		if n, err := strconv.Atoi(v); err == nil && n > 1024 && n < 65536 {
			conf.Port = n
		}
	case "WIDTH":
		if n, err := strconv.Atoi(v); err == nil && n > 300 {
			conf.Width = n
		}
	case "HEIGHT":
		if n, err := strconv.Atoi(v); err == nil && n > 300 {
			conf.Height = n
		}
	case "PROBE", "TIMEOUT":
		if n, err := strconv.Atoi(v); err == nil && n > 0 && n < 60 {
			conf.Probe = n
		}
	}
}

// 처음 실행하면 이 프로그램 옆에 만들어 두는 설정 파일
const SAMPLE_INI = `# 한일 라벨 발행기 설정
# 고친 뒤에는 프로그램을 껐다 켜 주세요.

# 포털 주소 — 사내 서버(고정)
URL=http://192.168.1.30:8820

# 인쇄 방식
#   dialog = 인쇄 창이 뜹니다. 바코드 프린터 / 레이저 프린터를 그때그때 고릅니다.
#   silent = 인쇄 창 없이 이 PC 의 «기본 프린터»로 바로 나갑니다.
#            (라벨 프린터를 기본 프린터로 지정해 두세요)
PRINT=dialog

# 자동 로그인 계정 — 비워 두면 처음 켤 때 화면에서 물어봅니다.
#   적어 두면 처음 켤 때 암호화해 옮기고 PASSWORD 줄은 저절로 지워집니다.
USER=
PASSWORD=

# 전체 화면(키오스크) — 1 이면 화면 전체를 씁니다. 끄기: Alt+F4
FULLSCREEN=0

# 바탕화면·시작 메뉴 아이콘 — 1 이면 켤 때마다 확인해 없으면 만듭니다
SHORTCUT=1

# 윈도우가 켜지면 저절로 띄우기 — 1 이면 켭니다(v2.8.0 부터 기본으로 켬)
#   끄려면 0 으로 바꾸고 프로그램을 한 번 껐다 켜세요(시작프로그램에서 빠집니다).
AUTOSTART=1

# 새 판이 나오면 저절로 받아, 키오스크가 3분 동안 쉴 때 바꿉니다 — 0 이면 끕니다
AUTOUPDATE=1

# 화면보호기 — 아무도 안 쓰면 몇 분 뒤에 시계 화면을 띄웁니다(0 이면 끔)
#   화면을 누르거나 라벨을 찍으면 바로 돌아옵니다.
SCREENSAVER=5
`

// 🚀 «윈도우가 켜지면 저절로» 를 기본으로(사용자 「윈도우가 실행하면 자동으로 실행되게」)
//
//	⚠ 예전 판이 만든 설정 파일에는 예전 기본값 AUTOSTART=0 이 적혀 있다 → 그대로 두면 이미 깔린 키오스크는 안 켜진다.
//	  새 판이 처음 켜질 때 **한 번만** 1 로 바꾸고 표시(«v2.8.0 부터 기본»)를 남긴다.
//	  표시가 있는 파일은 건드리지 않는다 — 그 뒤 누가 0 으로 바꿨으면 그 뜻을 따른다.
func migrateAutostart(ini string) {
	b, err := os.ReadFile(ini)
	if err != nil || strings.Contains(string(b), "v2.8.0 부터 기본") {
		return
	}
	lines := strings.Split(string(b), "\n")
	changed := false
	for i, ln := range lines {
		t := strings.ToUpper(strings.ReplaceAll(strings.TrimSpace(ln), " ", ""))
		if t == "AUTOSTART=0" {
			lines[i] = "# (v2.8.0 부터 기본으로 켬 — 끄려면 0)\r\nAUTOSTART=1\r"
			changed = true
		} else if strings.HasPrefix(t, "AUTOSTART=") {
			lines[i] = strings.TrimRight(ln, "\r") + "   # v2.8.0 부터 기본으로 켬\r"
			changed = true
		}
	}
	if !changed {
		return
	}
	if err := os.WriteFile(ini, []byte(strings.Join(lines, "\n")), 0o644); err == nil {
		logf("설정 파일: 윈도우가 켜지면 저절로 띄우기를 켰습니다(AUTOSTART=1)")
	}
}
