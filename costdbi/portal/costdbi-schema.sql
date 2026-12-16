-- ════════════════════════════════════════════════════════════════════
--   💰 원가계산서(DBI) — 포털 DB 스키마
--   명세 v1(연결키·sheets) + v2(공유 원가 자료 store). 포털은 내용(data)을 해석하지 않고 저장·돌려주기만 합니다.
--   ⚠ 포털 DB 가 MySQL/MariaDB 기준입니다(포털 코드의 IFNULL 로 추정). MSSQL 이면 아래로 바꾸세요:
--      BIGINT AUTO_INCREMENT → BIGINT IDENTITY,  LONGTEXT → NVARCHAR(MAX),  DATETIME → DATETIME2,
--      TINYINT → BIT,  CURRENT_TIMESTAMP → SYSDATETIME()
-- ════════════════════════════════════════════════════════════════════

-- ── 연결 키 (프로그램이 Bearer 로 들어옴) ─────────────────────
CREATE TABLE costdbi_key (
  id            BIGINT AUTO_INCREMENT PRIMARY KEY,
  user_id       INT          NOT NULL,          -- 키 주인(로그인 계정)
  user_name     VARCHAR(80)  NULL,              -- 키 주인 이름(Bearer 로 들어올 때 활동기록·표시용)
  name          VARCHAR(80)  NULL,              -- 키 이름(사람이 알아보게)
  key_hash      CHAR(64)     NOT NULL UNIQUE,   -- hk_... 의 SHA-256 (원문은 저장 안 함)
  created_at    DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
  last_used_at  DATETIME     NULL,
  last_ip       VARCHAR(45)  NULL,
  revoked       TINYINT      NOT NULL DEFAULT 0
);

-- ── 올라온 원가계산서 (프로그램이 보낸 결과 그대로 저장) ──────
CREATE TABLE costdbi_sheet (
  id            BIGINT AUTO_INCREMENT PRIMARY KEY,
  part_no       VARCHAR(80)  NOT NULL,
  kind          VARCHAR(12)  NOT NULL,          -- 단품 / 용접품
  part_name     VARCHAR(200) NULL,
  model         VARCHAR(80)  NULL,
  customer      VARCHAR(120) NULL,
  price         INT          NULL,              -- 견적가(정수)
  rev           INT          NOT NULL DEFAULT 1,
  summary_json  LONGTEXT     NULL,              -- 금액 요약
  errors_json   LONGTEXT     NULL,
  doc_json      LONGTEXT     NULL,              -- 표시용 문서(포털은 그리기만)
  photo_file    VARCHAR(300) NULL,              -- DATA_DIR/costdbi/ 파일 이름
  xlsx_file     VARCHAR(300) NULL,
  client        VARCHAR(40)  NULL,              -- "원가계산서 1.3"
  calc_at       VARCHAR(20)  NULL,
  created_by    INT          NULL,
  created_at    DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
  item_id          VARCHAR(80) NULL,            -- 품목 마스터 id (프로그램이 연결해 올림 — 품번보다 확실)
  program_part_no  VARCHAR(80) NULL,            -- 프로그램 안 원래 품번(참고용, 마스터 품번과 다를 때 표시)
  is_latest     TINYINT      NOT NULL DEFAULT 1 -- (part_no, kind) 중 최신만 1
);
CREATE INDEX ix_costdbi_sheet_key  ON costdbi_sheet(part_no, kind, is_latest);
CREATE INDEX ix_costdbi_sheet_item ON costdbi_sheet(item_id, is_latest);
-- 이미 만든 DB 라면 (MySQL):  ALTER TABLE costdbi_sheet ADD COLUMN item_id VARCHAR(80) NULL, ADD COLUMN program_part_no VARCHAR(80) NULL;
--                             CREATE INDEX ix_costdbi_sheet_item ON costdbi_sheet(item_id, is_latest);

-- ── 공유 원가 자료 (기준정보 판·단품·용접품) v2 ───────────────
--   kind: set(기준정보 판) / single(단품) / weld(용접품) / assy(조립품).  id: [A-Za-z0-9_-]{1,40}
CREATE TABLE costdbi_record (
  kind            VARCHAR(10)  NOT NULL,
  id              VARCHAR(40)  NOT NULL,
  rev             INT          NOT NULL,
  seq             BIGINT       NOT NULL,        -- 전체 변경 순번(이 값으로 since 동기화)
  deleted         TINYINT      NOT NULL DEFAULT 0,
  data_json       LONGTEXT     NULL,            -- 프로그램이 보낸 JSON 그대로(사진 base64 포함 가능)
  updated_by      INT          NULL,
  updated_by_name VARCHAR(80)  NULL,
  updated_at      DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (kind, id)
);
CREATE INDEX ix_costdbi_record_seq ON costdbi_record(seq);

CREATE TABLE costdbi_record_hist (            -- 모든 리비전 보관(되살리기)
  hid             BIGINT AUTO_INCREMENT PRIMARY KEY,
  kind            VARCHAR(10)  NOT NULL,
  id              VARCHAR(40)  NOT NULL,
  rev             INT          NOT NULL,
  deleted         TINYINT      NOT NULL DEFAULT 0,
  data_json       LONGTEXT     NULL,
  updated_by      INT          NULL,
  updated_by_name VARCHAR(80)  NULL,
  updated_at      DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX ix_costdbi_hist_key ON costdbi_record_hist(kind, id, rev);

CREATE TABLE costdbi_seq (                      -- 전체 변경 순번(쓰기마다 +1, 트랜잭션)
  one   TINYINT   NOT NULL PRIMARY KEY DEFAULT 1,   -- 한 줄만
  value BIGINT    NOT NULL DEFAULT 0
);
INSERT INTO costdbi_seq (one, value) VALUES (1, 0);

-- ── 품목 ↔ 원가 수동 연결 (품번·포털ID 로 못 찾을 때 사람이 직접 이음) ──
--   target: 'sheet'(올라온 원가계산서 id) / 'store'(공유자료 레코드).  품목수정 권한자만 만든다.
CREATE TABLE costdbi_link (
  id          BIGINT AUTO_INCREMENT PRIMARY KEY,
  item_id     VARCHAR(80)  NOT NULL,              -- 품목 마스터 id
  target      VARCHAR(10)  NOT NULL,              -- 'sheet' | 'store'
  kind        VARCHAR(12)  NULL,                  -- store 일 때 single/weld/assy (sheet 는 그 자체로 충분)
  rec_id      VARCHAR(80)  NOT NULL,              -- sheet id(숫자문자열) 또는 store 레코드 id
  linked_by   INT          NULL,
  linked_by_name VARCHAR(80) NULL,
  linked_at   DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
  UNIQUE (item_id, target, rec_id)
);
CREATE INDEX ix_costdbi_link_item ON costdbi_link(item_id);
