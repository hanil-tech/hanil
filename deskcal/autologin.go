package main

// ── 🔑 30일 자동 로그인 ─────────────────────────────────────
//
//	사용자 「달력이 계속 로그인을 해야 하는데, 한 번 해 놓으면 30일 동안은 그냥 로그인하게」
//	⭐ 포털 세션은 포털이 정한 만큼(보통 하루 안팎)만 산다 — 쿠키만 들고 있으면 세션이 끝날 때마다 다시 로그인해야 했다.
//	  그래서 포털 로그인 화면으로 **한 번 로그인할 때** 아이디·비밀번호를 이 PC·이 윈도우 사용자만 풀 수 있게
//	  암호화(DPAPI)해 두고, 30일 동안은 세션이 끝나면 관문이 조용히 다시 로그인한다(라벨 발행기와 같은 방식).
//	⚠ 30일이 지나면 지운다(그때 한 번 다시 로그인하면 또 30일). 로그아웃하면 바로 지운다.
//	⚠ 2단계 인증을 쓰는 계정은 저절로 로그인할 수 없다 — 그때는 예전처럼 로그인 화면으로.
//	⚠ 비밀번호가 바뀌어 저절로 로그인이 실패하면 지우고 로그인 화면으로.

import (
	"bytes"
	"encoding/json"
	"io"
	"net/http"
	"net/url"
	"os"
	"path/filepath"
	"strings"
	"sync"
	"time"
)

const autoLoginDays = 30

type savedLogin struct {
	User string    `json:"u"`
	Pass string    `json:"p"`
	At   time.Time `json:"at"` //  손으로 로그인한 때 — 여기서 30일
}

var (
	alMu      sync.Mutex
	alPending *savedLogin //  지금 포털로 보내는 로그인(성공하면 저장)
	alLastTry time.Time
	alLastOK  bool
)

func autoLoginFile() string { return filepath.Join(profileDir(), "autologin.dat") }

func loadLogin() *savedLogin {
	enc, err := os.ReadFile(autoLoginFile())
	if err != nil {
		return nil
	}
	raw, err := unprotect(enc)
	if err != nil {
		return nil
	}
	var s savedLogin
	if json.Unmarshal(raw, &s) != nil || s.User == "" || s.Pass == "" {
		return nil
	}
	if time.Since(s.At) > autoLoginDays*24*time.Hour {
		logf("자동 로그인 %d일이 지나 지웠습니다(%s)", autoLoginDays, s.User)
		clearLogin()
		return nil
	}
	return &s
}

func saveLogin(s *savedLogin) {
	raw, _ := json.Marshal(s)
	enc, err := protect(raw)
	if err != nil {
		logf("자동 로그인 암호화 실패: %v", err)
		return
	}
	_ = os.MkdirAll(profileDir(), 0o755)
	_ = os.WriteFile(autoLoginFile(), enc, 0o600)
	logf("자동 로그인을 켰습니다(%s · %d일)", s.User, autoLoginDays)
}

func clearLogin() { _ = os.Remove(autoLoginFile()) }

// 남은 날 — 없으면 -1
func autoLoginState() (string, int) {
	s := loadLogin()
	if s == nil {
		return "", -1
	}
	left := autoLoginDays - int(time.Since(s.At).Hours()/24)
	if left < 0 {
		left = 0
	}
	return s.User, left
}

func alUser() string { u, _ := autoLoginState(); return u }
func alDays() int    { _, d := autoLoginState(); return d }

// 포털 로그인 화면에서 보낸 POST /login — 아이디·비밀번호를 잠시 들고, 「로그인 유지」 를 켠다
func (g *gateway) captureLogin(r *http.Request) {
	b, err := io.ReadAll(io.LimitReader(r.Body, 64<<10))
	r.Body.Close()
	if err != nil {
		r.Body = io.NopCloser(bytes.NewReader(nil))
		return
	}
	form, err := url.ParseQuery(string(b))
	if err == nil && form.Get("username") != "" && form.Get("password") != "" {
		alMu.Lock()
		alPending = &savedLogin{User: form.Get("username"), Pass: form.Get("password"), At: time.Now()}
		alMu.Unlock()
		if form.Get("remember") == "" {
			form.Set("remember", "1")
		}
		b = []byte(form.Encode())
	}
	r.Body = io.NopCloser(bytes.NewReader(b))
	r.ContentLength = int64(len(b))
	r.Header.Set("Content-Length", itoa(len(b)))
}

// 포털이 그 로그인에 답했다 — 성공이면 저장(2단계 인증으로 가면 저장하지 않는다)
func (g *gateway) loginAnswered(res *http.Response) {
	alMu.Lock()
	p := alPending
	alPending = nil
	alMu.Unlock()
	if p == nil {
		return
	}
	loc := res.Header.Get("Location")
	lu, _ := url.Parse(loc)
	if res.StatusCode >= 400 || lu == nil || loc == "" || lu.Query().Get("err") != "" || strings.HasPrefix(lu.Path, "/2fa") || lu.Path == "/login" {
		if lu != nil && strings.HasPrefix(lu.Path, "/2fa") {
			logf("이 계정은 2단계 인증을 써서 자동 로그인을 켜지 않습니다(%s)", p.User)
		}
		return
	}
	saveLogin(p)
}

// 세션이 끝났다 — 저장해 둔 것으로 조용히 다시 로그인. 참이면 새 세션이 생겼다.
func (g *gateway) relogin(up *url.URL) bool {
	alMu.Lock()
	defer alMu.Unlock()
	//  ⚠ 여러 요청이 한꺼번에 와도 한 번만 · 실패했으면 1분 동안 다시 두드리지 않는다
	if time.Since(alLastTry) < 5*time.Second && alLastOK {
		return true
	}
	if time.Since(alLastTry) < time.Minute && !alLastOK {
		return false
	}
	s := loadLogin()
	if s == nil {
		return false
	}
	alLastTry = time.Now()
	cl := &http.Client{Transport: g.transport(up), Timeout: 15 * time.Second,
		CheckRedirect: func(*http.Request, []*http.Request) error { return http.ErrUseLastResponse }}
	form := url.Values{"username": {s.User}, "password": {s.Pass}, "remember": {"1"}, "next": {startPath}}
	req, err := http.NewRequest(http.MethodPost, up.String()+"/login", strings.NewReader(form.Encode()))
	if err != nil {
		alLastOK = false
		return false
	}
	req.Header.Set("Content-Type", "application/x-www-form-urlencoded")
	req.Header.Set("Origin", up.Scheme+"://"+up.Host)
	req.Header.Set("Referer", up.String()+"/")
	res, err := cl.Do(req)
	if err != nil {
		logf("자동 로그인: 포털에 연결하지 못함: %v", err)
		alLastOK = false
		return false
	}
	res.Body.Close()
	g.box.set(res.Cookies())
	lu, _ := url.Parse(res.Header.Get("Location"))
	if res.StatusCode >= 400 || lu == nil || lu.Query().Get("err") != "" || strings.HasPrefix(lu.Path, "/2fa") || lu.Path == "/login" {
		why := "포털이 받지 않음"
		if lu != nil && lu.Query().Get("err") != "" {
			why = lu.Query().Get("err")
		}
		logf("자동 로그인 실패(%s): %s — 저장해 둔 것을 지웁니다", s.User, why)
		clearLogin()
		alLastOK = false
		return false
	}
	logf("세션이 끝나 자동으로 다시 로그인했습니다(%s)", s.User)
	alLastOK = true
	return true
}

// 같은 GET 을 새 세션으로 한 번 더 — 답을 res 에 옮겨 담는다
func (g *gateway) refetch(res *http.Response, up *url.URL) bool {
	req := res.Request
	if req.Method != http.MethodGet {
		return false
	}
	nr, err := http.NewRequest(http.MethodGet, req.URL.String(), nil)
	if err != nil {
		return false
	}
	for k, v := range req.Header {
		if k != "Cookie" {
			nr.Header[k] = v
		}
	}
	for _, c := range g.box.list() {
		nr.AddCookie(c)
	}
	cl := &http.Client{Transport: g.transport(up), Timeout: 60 * time.Second,
		CheckRedirect: func(*http.Request, []*http.Request) error { return http.ErrUseLastResponse }}
	r2, err := cl.Do(nr)
	if err != nil {
		return false
	}
	if r2.StatusCode == http.StatusUnauthorized || (r2.StatusCode >= 300 && r2.StatusCode < 400) {
		r2.Body.Close()
		return false
	}
	g.box.set(r2.Cookies())
	res.Body.Close()
	res.StatusCode, res.Status, res.Header, res.Body, res.ContentLength = r2.StatusCode, r2.Status, r2.Header, r2.Body, r2.ContentLength
	res.Header.Del("Set-Cookie")
	return true
}

func itoa(n int) string {
	b, _ := json.Marshal(n)
	return string(b)
}
