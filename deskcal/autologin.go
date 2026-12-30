package main

// ── 🔑 자동 로그인 없음 (1.7.1~) ──────────────────────────────
//
//	사용자 「캘린더는 자동 로그인 없게 하자」
//	⭐ 예전(1.5.0~1.7.0)에는 한 번 로그인하면 아이디·비밀번호를 암호화(DPAPI)해 두고 30일 동안 저절로 다시 로그인했고,
//	  포털 세션 쿠키도 파일(session.dat)에 두어 껐다 켜도 로그인이 이어졌다.
//	⭐ 이제는 **달력을 켤 때마다 포털 로그인 화면으로 로그인**한다. 켜 있는 동안은 포털 세션이 사는 만큼만 쓰고,
//	  세션이 끝나면 다시 로그인하라고 안내한다. 비밀번호·세션은 파일에 남기지 않는다.
//	⚠ 예전 판이 남긴 autologin.dat(저장한 비밀번호) · session.dat(세션)은 켤 때 지운다(forgetSaved).

import (
	"encoding/json"
	"net/http"
	"net/url"
	"os"
	"path/filepath"
)

func autoLoginFile() string { return filepath.Join(profileDir(), "autologin.dat") }

// 예전 판이 남긴 저장 로그인·세션 파일 지우기 — 켤 때 한 번
func forgetSaved() {
	for _, f := range []string{autoLoginFile(), autoLoginFile() + ".bak", sessionFile(), sessionFile() + ".bak"} {
		if err := os.Remove(f); err == nil {
			logf("예전 자동 로그인 자료를 지웠습니다: %s", filepath.Base(f))
		}
	}
}

func clearLogin() { _ = os.Remove(autoLoginFile()) }

// 아래는 예전 자동 로그인 자리 — 이제는 아무것도 하지 않는다(관문 코드가 부르는 곳은 그대로 둔다)
func alUser() string                                            { return "" }
func alDays() int                                               { return 0 }
func (g *gateway) captureLogin(r *http.Request)                 {}
func (g *gateway) loginAnswered(res *http.Response)             {}
func (g *gateway) relogin(up *url.URL) bool                     { return false }
func (g *gateway) refetch(res *http.Response, up *url.URL) bool { return false }

func itoa(n int) string {
	b, _ := json.Marshal(n)
	return string(b)
}
