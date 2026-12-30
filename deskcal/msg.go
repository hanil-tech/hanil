package main

// ── 💬 직원 메시지 · 📱 문자 보내기 ─────────────────────────
//
//	사용자 「문자 보내기도 하고 직원들끼리 메시지 보내기도 추가하자」
//	⚠ 포털 원본이 이 저장소에 없어 메신저·문자 API 의 모양을 모른다 → 따로 흉내 내면 틀린다.
//	⭐ 포털에 **이미 있는 화면**(메신저 /chat · 문자 보내기 화면)을 달력 창 안의 틀(iframe)에 그대로 띄운다.
//	  보내기 규칙(누구에게 · 몇 자 · 요금 · 기록)은 전부 포털이 정한다. 달력은 길만 열어 준다.
//	  ① 메신저 화면은 /chat(포털 앱도 같은 주소를 쓴다). 문자 화면은 포털 첫 화면·메뉴에서 「문자」·sms 링크를 찾고,
//	     흔한 주소(/sms …)도 물어 스스로 찾는다. 못 찾으면 ⚙ 설정에서 주소를 넣을 수 있다.
//	  ② 그 화면의 스크립트에서 쓰는 API 주소를 뽑아, 메시지·문자에 해당하는 것(/api/chat/… · /api/sms/… 등)만
//	     쓰기(POST …)를 통과시킨다. 그 화면에서 부르는 읽기(GET /api/…)는 통과시킨다(사람 목록 · 내 정보 등).
//	  ③ 틀 안에서 포털의 다른 화면으로 가려 하면 「포털에서 열기」 안내를 보인다(달력 화면이 틀 안에 또 뜨지 않게).
//	⚠ 쓰기는 이 창(같은 출처)에서 온 것만 — 다른 웹사이트가 127.0.0.1 로 몰래 보내는 것은 막는다(gateway.go sameOrigin).

import (
	"encoding/json"
	"net/http"
	"net/url"
	"os"
	"path/filepath"
	"regexp"
	"strings"
	"sync"
	"time"
)

type msgPages struct {
	Chat   string   `json:"chat"`   //  메신저 화면(예: /chat)
	SMS    string   `json:"sms"`    //  문자 보내기 화면(예: /sms)
	Manual string   `json:"manual"` //  사람이 ⚙ 에서 넣은 문자 화면 주소
	Writes []string `json:"writes"` //  쓰기를 통과시킬 API(…/ 로 끝나면 그 아래 전부)
	At     int64    `json:"at"`
	Ver    string   `json:"ver"`
	Log    []string `json:"log"`
}

var (
	mpMu   sync.Mutex
	mpNow  msgPages
	mpBusy bool
)

var (
	reAnyAPI   = regexp.MustCompile(`["'\x60](/api/[A-Za-z0-9_\-/.]+)`)
	reScript   = regexp.MustCompile(`<script[^>]+src=["'](/[^"'?#]+\.js)`)
	reLinkText = regexp.MustCompile(`(?is)href=["'](/[A-Za-z0-9_\-/]*)["'][^>]*>(.{0,80}?)</a>`)
	reSMSPath  = regexp.MustCompile(`["'\x60](/[A-Za-z0-9_\-/]*(?:sms|SMS|Sms|mms|lms)[A-Za-z0-9_\-/]*)["'\x60]`)
	reTag      = regexp.MustCompile(`<[^>]+>`)
	//  쓰기를 열어 줄 API 의 첫 마디 — 메시지·문자 말고는 열지 않는다
	reChatSeg = regexp.MustCompile(`(?i)^(chat|msg|message|messages|messenger|dm|talk|note|notes)$`)
	reSMSSeg  = regexp.MustCompile(`(?i)(sms|mms|lms|msg|message|text|munja)`)
	//  ⚠ 어떤 화면에서 나왔든 이 첫 마디는 쓰기를 열지 않는다
	reNeverSeg = regexp.MustCompile(`(?i)^(appr|apprdoc|admin|auth|login|logout|2fa|cal|user|users|perm|perms|my-perms|config|settings|backup|db|sql|exec|file|files|upload)$`)
	reSafePage = regexp.MustCompile(`^/[A-Za-z0-9_\-/]{1,80}$`)
)

var smsGuess = []string{"/sms", "/sms/send", "/smssend", "/sms_send", "/m/sms", "/message/sms", "/msg/sms", "/tools/sms", "/mms", "/munja"}
var chatGuess = []string{"/chat", "/messenger", "/m/chat"}

func mpFile() string { return filepath.Join(profileDir(), "msgpages.json") }

func loadMsgPages() {
	b, err := os.ReadFile(mpFile())
	if err != nil {
		return
	}
	var m msgPages
	if json.Unmarshal(b, &m) == nil {
		if m.Ver != VERSION {
			m.At = 0 //  판이 바뀌면 다시 찾는다
		}
		mpMu.Lock()
		mpNow = m
		mpMu.Unlock()
	}
}

func saveMsgPages(m msgPages) {
	mpMu.Lock()
	mpNow = m
	mpMu.Unlock()
	b, _ := json.MarshalIndent(m, "", " ")
	_ = os.WriteFile(mpFile(), b, 0o600)
}

func curMsgPages() msgPages {
	mpMu.Lock()
	defer mpMu.Unlock()
	return mpNow
}

// 틀에 띄우는 포털 화면인가
func isEmbedPage(p string) bool {
	if p == "" {
		return false
	}
	m := curMsgPages()
	return p == m.Chat || p == m.SMS
}

// 그 화면들이 쓰는 메시지·문자 API(쓰기 허용)인가
func embedWrite(p string) bool {
	m := curMsgPages()
	for _, w := range m.Writes {
		if w == p || (strings.HasSuffix(w, "/") && strings.HasPrefix(p, w)) {
			return !strings.Contains(p, "..")
		}
	}
	return false
}

// 틀 안의 포털 화면이 부른 것인가(읽기만 넓혀 준다)
func fromEmbed(r *http.Request) bool {
	ref, err := url.Parse(r.Header.Get("Referer"))
	if err != nil || ref.Host != r.Host {
		return false
	}
	return isEmbedPage(ref.Path)
}

func isLoginHTML(b []byte) bool {
	s := string(b)
	return strings.Contains(s, `action="/login"`) || strings.Contains(s, `action="/2fa`)
}

// 화면 하나 받기 — 200 HTML 이고 로그인 화면이 아니면
func (g *gateway) pageOK(up *url.URL, p string) (string, bool) {
	st, b, ct := g.portalGet(up, p)
	if st != 200 || !strings.Contains(ct, "html") || isLoginHTML(b) || len(b) < 40 {
		return "", false
	}
	return string(b), true
}

// 화면과 그 화면이 불러오는 스크립트(같은 포털 · 최대 8개)에서 API 주소 모으기
func (g *gateway) pageAPIs(up *url.URL, html string) []string {
	src := html
	n := 0
	for _, m := range reScript.FindAllStringSubmatch(html, -1) {
		if n >= 8 || strings.HasPrefix(m[1], "//") {
			continue
		}
		n++
		if st, b, _ := g.portalGet(up, m[1]); st == 200 {
			src += "\n" + string(b)
		}
	}
	seen := map[string]bool{}
	var out []string
	for _, m := range reAnyAPI.FindAllStringSubmatch(src, -1) {
		a := m[1]
		if !seen[a] {
			seen[a] = true
			out = append(out, a)
		}
	}
	return out
}

// 쓰기를 열어 줄 주소 고르기 — 첫 마디가 메시지·문자인 것만, 그 아래 전부(…/)
func writeRules(apis []string, seg *regexp.Regexp) []string {
	seen := map[string]bool{}
	var out []string
	add := func(s string) {
		if !seen[s] {
			seen[s] = true
			out = append(out, s)
		}
	}
	for _, a := range apis {
		parts := strings.Split(strings.TrimPrefix(a, "/api/"), "/")
		first := parts[0]
		if first == "" || reNeverSeg.MatchString(first) {
			continue
		}
		if seg == reSMSSeg {
			//  문자: 첫 마디에 sms·msg … 가 들어 있거나, 다음 마디가 그런 것(/api/tools/sms …)
			if reSMSSeg.MatchString(first) {
				add("/api/" + first + "/")
				add("/api/" + first)
			} else if len(parts) > 1 && reSMSSeg.MatchString(parts[1]) {
				add("/api/" + first + "/" + parts[1] + "/")
				add("/api/" + first + "/" + parts[1])
			}
			continue
		}
		if seg.MatchString(first) {
			add("/api/" + first + "/")
			add("/api/" + first)
		}
	}
	return out
}

// 메신저·문자 화면 찾기 — 로그인돼 있어야 한다
func (g *gateway) discoverMsg() msgPages {
	mpMu.Lock()
	if mpBusy {
		m := mpNow
		mpMu.Unlock()
		return m
	}
	mpBusy = true
	manual := mpNow.Manual
	mpMu.Unlock()
	defer func() { mpMu.Lock(); mpBusy = false; mpMu.Unlock() }()

	out := msgPages{Manual: manual, At: time.Now().UnixMilli(), Ver: VERSION}
	up := g.current()
	if up == nil {
		out.Log = append(out.Log, "포털에 연결되지 않음")
		return out
	}
	var writes []string
	//  ① 메신저
	for _, p := range chatGuess {
		if html, ok := g.pageOK(up, p); ok {
			out.Chat = p
			apis := g.pageAPIs(up, html)
			writes = append(writes, "/api/chat/")
			writes = append(writes, writeRules(apis, reChatSeg)...)
			out.Log = append(out.Log, "메신저 화면: "+p+" · 쓰는 API "+itoa(len(apis))+"개")
			break
		}
		out.Log = append(out.Log, "메신저 아님: "+p)
	}
	//  ② 문자 — 사람이 넣은 주소 → 첫 화면·메뉴의 「문자」 링크 → 흔한 주소
	var cands []string
	if manual != "" {
		cands = append(cands, manual)
	}
	for _, home := range []string{"/", "/m", "/mywork", "/dashboard", "/main", "/home"} {
		html, ok := g.pageOK(up, home)
		if !ok {
			continue
		}
		for _, m := range reLinkText.FindAllStringSubmatch(html, -1) {
			txt := strings.TrimSpace(reTag.ReplaceAllString(m[2], ""))
			if strings.Contains(txt, "문자") || strings.Contains(strings.ToLower(m[1]), "sms") {
				cands = append(cands, m[1])
			}
		}
		for _, m := range reSMSPath.FindAllStringSubmatch(html, -1) {
			if !strings.HasPrefix(m[1], "/api/") {
				cands = append(cands, m[1])
			}
		}
	}
	cands = append(cands, smsGuess...)
	tried := map[string]bool{}
	for _, p := range cands {
		if tried[p] || !reSafePage.MatchString(p) || strings.HasPrefix(p, "/api/") || p == startPath {
			continue
		}
		tried[p] = true
		if len(tried) > 20 {
			break
		}
		html, ok := g.pageOK(up, p)
		if !ok {
			out.Log = append(out.Log, "문자 화면 아님: "+p)
			continue
		}
		apis := g.pageAPIs(up, html)
		w := writeRules(apis, reSMSSeg)
		//  사람이 넣은 주소가 아니면 — 문자 API 를 실제로 쓰는 화면이어야 한다(엉뚱한 화면을 고르지 않게)
		if p != manual && len(w) == 0 {
			out.Log = append(out.Log, "문자 API 가 안 보임: "+p)
			continue
		}
		out.SMS = p
		writes = append(writes, w...)
		out.Log = append(out.Log, "문자 화면: "+p+" · 열어 준 API "+strings.Join(w, " "))
		break
	}
	if out.SMS == "" {
		out.Log = append(out.Log, "문자 화면을 못 찾음 — ⚙ 설정에 포털의 문자 보내기 화면 주소를 넣어 주세요")
	}
	seenW := map[string]bool{}
	for _, w := range writes {
		if !seenW[w] {
			seenW[w] = true
			out.Writes = append(out.Writes, w)
		}
	}
	saveMsgPages(out)
	logf("메시지·문자 화면 찾기: 메신저=%q 문자=%q 쓰기=%v", out.Chat, out.SMS, out.Writes)
	return out
}

// 틀 안에 넣는 도우미 — 달력이 보낸 「이 방 열기」 · 「이 글 넣기」 를 받는다(같은 출처끼리만)
const embedHelper = `<script>(function(){
window.addEventListener('message',function(e){
 if(e.origin!==location.origin)return; var d=e.data||{};
 if(d.hanilFill!=null){ var n=0,iv=setInterval(function(){ n++;
   var t=[].slice.call(document.querySelectorAll('textarea')).filter(function(x){return x.offsetParent&&!x.disabled;})
     .sort(function(a,b){return b.clientWidth*b.clientHeight-a.clientWidth*a.clientHeight;})[0];
   if(t){clearInterval(iv); t.value=d.hanilFill; t.dispatchEvent(new Event('input',{bubbles:true})); t.dispatchEvent(new Event('change',{bubbles:true})); t.focus();}
   if(n>40)clearInterval(iv);},250); }
 if(d.hanilChan!=null){ var k=0,jv=setInterval(function(){ k++;
   try{ if(typeof selChan==='function'&&typeof CHANS!=='undefined'&&CHANS.some(function(c){return String(c.id)===String(d.hanilChan);})){clearInterval(jv); selChan(isNaN(+d.hanilChan)?d.hanilChan:+d.hanilChan);} }catch(x){}
   if(k>40)clearInterval(jv);},250); }
});
try{ parent.postMessage({hanilEmbed:location.pathname},location.origin); }catch(x){}
})();</script>`

// 틀 안에서 달력이 못 여는 포털 화면으로 가려 할 때
func embedBlocked(w http.ResponseWriter, p string) {
	w.Header().Set("Content-Type", "text/html; charset=utf-8")
	w.Header().Set("Cache-Control", "no-store")
	q, _ := json.Marshal(p)
	_, _ = w.Write([]byte(`<!doctype html><meta charset="utf-8"><body style="font:15px/1.6 'Malgun Gothic',sans-serif;color:#444;text-align:center;padding:60px 20px">` +
		`<div style="font-size:40px">🌐</div><b>이 화면은 달력 안에서 열 수 없습니다</b><br><span style="color:#888">` + htmlEsc(p) + `</span><br><br>` +
		`<button id="o" style="border:0;background:#2954A5;color:#fff;border-radius:8px;padding:9px 20px;font-size:15px;cursor:pointer">포털에서 열기</button> ` +
		`<button onclick="history.back()" style="border:1px solid #ccc;background:#fff;border-radius:8px;padding:9px 20px;font-size:15px;cursor:pointer">← 돌아가기</button>` +
		`<script>document.getElementById('o').onclick=function(){fetch('/__cal/open?u='+encodeURIComponent(` + string(q) + `));};</script></body>`))
}

// 이 관문은 이 PC 안에서만 — 다른 이름으로 불렀으면(DNS 바꿔치기) 받지 않는다
func localHost(h string) bool {
	host := h
	if i := strings.LastIndex(h, ":"); i >= 0 && !strings.HasSuffix(h, "]") {
		host = h[:i]
	}
	return host == "127.0.0.1" || host == "localhost" || host == "[::1]"
}

// 쓰기는 이 창(같은 주소)에서 온 것만 — 브라우저는 다른 사이트에서 보낸 쓰기에 Origin · Sec-Fetch-Site 를 붙인다
func sameOrigin(r *http.Request) bool {
	if o := r.Header.Get("Origin"); o != "" && o != "http://"+r.Host {
		return false
	}
	switch r.Header.Get("Sec-Fetch-Site") {
	case "cross-site", "same-site":
		return false
	}
	return true
}
