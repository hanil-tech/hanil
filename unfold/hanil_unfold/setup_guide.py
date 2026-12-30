"""설치 · 설정 안내 — 같이 받으면 좋은 프로그램 (모두 무료) 과 프로그램 안에서 위치를 지정하는 법, 문의처.

[설정·도움말 → 설치 · 설정 안내] 창과 README 의 같은 절에서 쓴다. 전부 선택 사항: 없어도 STEP · IGES · DXF 전개는 된다.
"""
from __future__ import annotations

import html as _html
import sys

from . import company

CONTACT_EMAIL = "hanil@hanil-steel.com"
CONTACT_LINE = (f"궁금한 점 · 안 되는 것 · 바라는 기능은 메일로 보내 주세요: {CONTACT_EMAIL}  "
                "(쓰신 버전 — 프로그램 정보 — 과 문제의 파일 · 화면 사진을 같이 보내 주시면 빠릅니다)")

# (이름, 무엇에 쓰나, 받는 곳, 설치 위치, 프로그램 안에서 지정하는 법, 확인하는 법)
TOOLS = [
    {
        "name": "FieldCraft (유한요소 해석)",
        "why": "[해석 → 강도 해석] — 부품에 하중을 걸어 응력 · 처짐 · 안전율을 푼다. 오픈소스 (MIT / Apache-2.0), AI · 계정 · 인터넷 불필요.",
        "url": "https://github.com/tangency-labs/fieldcraft/releases/latest",
        "get": "Assets 에서 fieldcraft-<버전>-windows-x64.zip (0.11 이상) 을 받는다. 설치 프로그램이 아니라 zip 이다.",
        "where": "zip 을 풀어 C:\\Program Files\\FieldCraft (또는 아무 폴더) 에 둔다. 안에 fieldcraft.exe · fieldcraft-cli.exe 가 있다.",
        "set": "[설치 · 설정 안내 → 받아서 설치] 또는 설치 프로그램의 [같이 받기] 로 받으면 지정할 것 없음 (%LOCALAPPDATA%\\HanilUnfold\\tools\\fieldcraft). "
               "직접 풀었으면 [설정·도움말 → FieldCraft 위치 설정 (강도 해석)] 에서 fieldcraft-cli.exe 를 고른다. Program Files · "
               "Downloads · PATH · FIELDCRAFT_CLI 환경 변수에 있으면 저절로 찾는다.",
        "check": "[해석 → 강도 해석] 을 열었을 때 면 목록이 채워지면 됨. '설치 안내' 탭이 보이면 아직 못 찾은 것.",
    },
    {
        "name": "Serpentine3D (Rhino · SketchUp 열기)",
        "why": "Rhino .3dm · SketchUp .skp (ModraUp 로 만든 것 포함) · .serp 를 STEP 으로 바꿔 연다. 오픈소스 NURBS 모델러.",
        "url": "https://github.com/chisomobanzi/Serpentine3D/releases/latest",
        "get": "윈도우 설치 파일 (Serpentine3D-Setup.exe) 을 받아 설치한다. 기본 위치 C:\\Program Files\\Serpentine3D\\serp3d.exe.",
        "where": "기본 설치 위치면 저절로 찾는다. 파이썬으로 깔았으면 (pip install) serp3d-batch 가 PATH 에 생겨 화면 없이 바뀐다.",
        "set": "[설치 · 설정 안내 → 받아서 설치] 또는 설치 프로그램의 [같이 받기] 로 받으면 지정할 것 없음. 직접 깔았으면 "
               "[설정·도움말 → Serpentine3D 위치 설정] 에서 serp3d.exe (또는 serp3d-batch) 를 고른다.",
        "check": ".3dm 이나 .skp 를 열면 Serpentine3D 가 (설치판은 잠깐 떠서) STEP 을 만들고 전개 화면에 나온다. "
                 "안의 AI 비서 기능은 이 프로그램이 쓰지 않는다.",
    },
    {
        "name": "Blender (.blend · FBX · USD 열기)",
        "why": "Blender 파일과 바이너리 FBX · USD 를 메시로 뽑아 연다 (STL · OBJ · glTF · DAE · 3MF 는 Blender 없이 바로 열림). 오픈소스.",
        "url": "https://www.blender.org/download/",
        "get": "윈도우 설치 파일 (blender-<버전>-windows-x64.msi) 을 받아 설치한다.",
        "where": "기본 위치 C:\\Program Files\\Blender Foundation\\Blender <버전>\\blender.exe 면 저절로 찾는다.",
        "set": "[설치 · 설정 안내 → 받아서 설치] 를 누르면 winget 으로 설치 (윈도우 10/11). 직접 깔았으면 "
               "[설정·도움말 → Blender 위치 설정 (.blend · FBX 열기)] 에서 blender.exe 를 고른다 (BLENDER_EXE 환경 변수도 됨).",
        "check": ".blend 파일을 열어 3D 가 보이면 됨. 못 찾으면 '위치 고르기' 단추가 있는 안내가 뜬다.",
    },
    {
        "name": "ODA File Converter (DWG 열기)",
        "why": "AutoCAD .dwg (2D 도면 → 블랭크 평판, 3D 솔리드) 를 DXF 로 바꿔 읽는다. Open Design Alliance 무료 배포.",
        "url": "https://www.opendesign.com/guestfiles/oda_file_converter",
        "get": "ODA 사용권이 재배포를 제한하므로 설치 파일 · 인터넷으로 받아 주지 않는다. 위 주소에서 윈도우 64-bit MSI 를 받아 "
               "(이름 · 메일 입력) 회사 공유 폴더에 ODAFileConverter-Setup.msi 이름으로 둔다. 설치 프로그램 (HanilUnfold-Setup.exe) 과 "
               "같은 폴더에 있으면 설치할 때 [같이 설치할 프로그램 → ODA File Converter] 가 나타나 조용히 설치한다.",
        "where": "기본 위치 C:\\Program Files\\ODA\\ODAFileConverter <버전>\\ODAFileConverter.exe 면 저절로 찾는다.",
        "set": "[설치 · 설정 안내 → ODA File Converter 설치 (회사 폴더의 MSI)] 로 MSI 를 골라 설치하면 위치가 자동 기록. 직접 깔았으면 "
               "[설정·도움말 → DWG 변환기 위치] 에서 ODAFileConverter.exe 를 고른다 (LibreDWG 의 dwg2dxf 도 됨).",
        "check": ".dwg 를 열면 바로 도면이 나온다. 안 되면 AutoCAD 에서 DXF 로 저장해 열어도 된다.",
    },
    {
        "name": "CATIA · 솔리드웍스 · 인벤터 (고유 형식 열기, 선택)",
        "why": ".CATPart · .sldprt · .ipt 같은 CAD 고유 형식을 STEP 으로 바꿔 연다. 이 PC 에 그 CAD 가 깔려 있을 때만 (CAD 가 잠깐 켜졌다 꺼짐).",
        "url": "",
        "get": "따로 받을 것 없음. CAD Exchanger 같은 유료 변환기가 있으면 명령줄로 붙일 수 있다.",
        "where": "—",
        "set": "[설정·도움말 → CAD 변환기 설정] — 비워 두면 깔린 CAD 를 자동으로 쓰고, 변환기가 있으면 "
               "\"…\\ExchangerConv.exe\" -i \"{in}\" -e \"{out}\" 처럼 명령을 적는다.",
        "check": "CAD 도 변환기도 없으면 그 CAD 에서 STEP (AP214) 으로 저장해 여는 안내가 뜬다.",
    },
]

STEPS = [
    "설치 파일 HanilUnfold-Setup.exe (전체판) 또는 HanilUnfoldLite-Setup.exe (전개 전용판) 를 받아 설치한다 — "
    "https://github.com/hanil-tech/hanil/releases/tag/unfold-latest",
    "켤 때마다 새 버전을 자동 확인한다 (1.59.1 이상). 새 버전이 있으면 알림이 뜨고 [지금 설치] 를 누르면 받아 설치 후 다시 켜진다. "
    "안 뜨면 [설정·도움말 → 업데이트 확인] 으로 직접 확인 (회사 서버를 쓰면 거기서 주소를 바꾼다).",
    "STEP · IGES · DXF · STL 등은 바로 열린다. 아래 프로그램은 필요한 것만 — 설치할 때 [같이 받을 프로그램] 에서 체크하거나, "
    "프로그램 안 [설정·도움말 → 설치 · 설정 안내] 의 [받아서 설치] 단추로 공식 배포처에서 받아 내 계정에 설치한다 "
    "(FieldCraft 약 330 MB · Serpentine3D 약 125 MB · Blender 는 winget 으로). 직접 깔았으면 위치만 한 번 지정 (기본 위치면 저절로 찾음).",
    "설정은 사용자별로 저장된다 (윈도우 레지스트리 HKEY_CURRENT_USER\\Software\\HanilUnfold). 다른 PC 에서는 다시 지정한다.",
]


def html() -> str:
    """도움말 창용 HTML."""
    out = [f"<h2>설치 · 설정 안내</h2><p>{company.PRODUCT} — {company.NAME}</p><ol>"]
    out += [f"<li>{_html.escape(s)}</li>" for s in STEPS]
    out.append("</ol><h3>같이 쓰는 프로그램 (모두 무료 · 선택)</h3>")
    for raw in TOOLS:
        t = {k: _html.escape(v) for k, v in raw.items()}           # <버전> 같은 꺾쇠가 태그로 먹히지 않게
        link = f" — <a href='{raw['url']}'>{raw['url']}</a>" if raw["url"] else ""
        out.append(f"<p><b>{t['name']}</b>{link}<br>"
                   f"<b>쓰임</b> {t['why']}<br><b>받기</b> {t['get']}<br><b>위치</b> {t['where']}<br>"
                   f"<b>지정</b> {t['set']}<br><b>확인</b> {t['check']}</p>")
    out.append(f"<h3>문의</h3><p>{CONTACT_LINE.replace(CONTACT_EMAIL, f'<a href=\"mailto:{CONTACT_EMAIL}\">{CONTACT_EMAIL}</a>')}</p>")
    return "".join(out)


def markdown() -> str:
    """README 절 (make_readme 가 아니라 손으로 붙여 넣을 때 참고)."""
    out = ["## 설치 · 설정 안내 (같이 받을 프로그램)", ""]
    out += [f"{i}. {s}" for i, s in enumerate(STEPS, 1)]
    out += ["", "| 프로그램 | 쓰임 | 받는 곳 | 프로그램 안에서 지정 |", "|---|---|---|---|"]
    for t in TOOLS:
        out.append(f"| {t['name']} | {t['why']} | {t['url'] or '—'} | {t['set']} |")
    out += ["", CONTACT_LINE, ""]
    return "\n".join(out)


def status() -> list[tuple[str, str]]:
    """지금 PC 에서 찾았는지 — (이름, 경로 또는 '못 찾음')."""
    from . import blenderbridge, dxf2d, fieldcraftbridge, serpbridge
    rows = [("FieldCraft", fieldcraftbridge.find_cli() or "못 찾음"),
            ("Serpentine3D", serpbridge.find_serp()[0] or "못 찾음"),
            ("Blender", blenderbridge.find_blender() or "못 찾음")]
    try:
        rows.append(("ODA File Converter", dxf2d.find_converter() or "못 찾음"))
    except AttributeError:
        pass
    if sys.platform == "win32":
        rows.append(("CATIA · 솔리드웍스 · 인벤터", "열 때 자동 확인 (COM)"))
    return rows
