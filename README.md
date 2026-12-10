# evs — VCF / NSX 9 維運腳本

| 目錄 / 檔案 | KB | 用途 |
|---|---|---|
| `kb385606-mp2policy.sh`, `Invoke-NsxMp2Policy.ps1` | [385606](https://knowledge.broadcom.com/external/article/385606) | NSX 升 9 precheck「MP Objects found in DB」：盤點 / promote / 清 bridge FW（本頁下方） |
| `kb452458-primary-datastore/` | [452458](https://knowledge.broadcom.com/external/article/452458) | Imported cluster 換 principal datastore：SDDC Manager inventory 匯出 / 更新 / 驗證 / 還原 |
| `kb319975-stale-host/` | [319975](https://knowledge.broadcom.com/external/article/319975) | NSX 主機 install / upgrade 因 stale host entry 失敗：本機 Python 掃 Manager/Policy/search index 殘留、search resync、force delete + poll、support report |
| `kb444900-fds-depot-cache/` | [444900](https://knowledge.broadcom.com/external/article/444900) | VCF 9.1 Fleet Depot Service：經 gateway 下載 binary / ISO、登入節點從快取取檔、清快取腳本做了什麼（文件，無腳本） |
| `aws-evs-addon-depot/` | [AWS 文件](https://docs.aws.amazon.com/evs/latest/userguide/addon-depot.html) | Amazon EVS 自訂 add-on depot：`aws evs get-depot-url` 取 URL → 加成 vLCM 下載來源 → 輪換 token；`mirror_depot.py` 把整個 depot 抓到本機（不含 depot 檔案本身） |

---

# KB 385606 → script

**KB**: [“Check for data inconsistencies in DB upgrade” NSX precheck error for VCF 9 upgrades — “MP Objects found in DB”](https://knowledge.broadcom.com/external/article/385606)

升級到 VCF / NSX 9 時 precheck 失敗：

```
UC MP - Check for data inconsistencies in DB
Found data inconsistencies: MP Objects found in DB before promotion for tables : <table_name, ...>,
please perform Manager to Policy promotion or delete the MP objects and retry the prechecks.
Delete any Bridge firewall section/rule if they exist and then retry the prechecks.
```

原因：VCF 9.0 已移除 MP Logical API 與 MP-to-Policy promotion 工具，殘留的 Manager 物件必須先
promote 成 Policy 物件或刪除，precheck 才會過。

## 檔案

| 檔案 | 用途 |
|---|---|
| `kb385606-mp2policy.sh` | **主要** — 直接在 NSX Manager appliance 上跑的 shell script |
| `Invoke-NsxMp2Policy.ps1` | 同功能的 PowerShell 版，給從 Windows 遠端跑的情境 |

---

## 在 NSX Manager 上跑（shell script）

只需要 `bash` + `curl` + `python3`（或 `jq`）—— NSX Manager appliance 都有。

### 上傳並執行

```bash
scp kb385606-mp2policy.sh admin@<nsx-manager>:/tmp/
```

在 NSX Manager 上：

```bash
st en
```

```bash
bash /tmp/kb385606-mp2policy.sh --action check
```

不帶參數時會互動式問目標與密碼，客戶不用記任何旗標：

```
NSX Manager IP or FQDN [localhost]: nsx-mgr.corp.local
Password for admin@nsx-mgr.corp.local:
```

`--host` 吃得下客戶可能打進來的各種寫法，都會正規化成同一個目標：

| 輸入 | 解析結果 |
|---|---|
| `10.20.30.40` | `10.20.30.40` |
| `nsx-mgr.corp.local` | `nsx-mgr.corp.local` |
| `nsx-mgr.corp.local:443` | host `nsx-mgr.corp.local` + port `443` |
| `https://nsx-mgr.corp.local/` | `nsx-mgr.corp.local` |
| `[2001:db8::1]` | `[2001:db8::1]` |
| 前後多打空白、FQDN 結尾多一個點 | 自動去掉 |
| `bad host`、`-bad.local`、`host:99999` | 擋下來並重問 |

在 NSX Manager 上跑就直接 Enter 用 `localhost`。密碼可用 `-p`、`NSX_PASSWORD` 環境變數，
或留空互動輸入（輸入時不回顯）。FQDN 若在該台機器上解不出來，連線前會先警告要檢查 DNS。

### 常用組合

```bash
# 1) 唯讀檢查（安全，正式環境隨時可跑）
bash kb385606-mp2policy.sh --action check
```

```bash
# 2) 檢查時順便啟動 migration-coordinator（否則盤點端點會回 500）
bash kb385606-mp2policy.sh --action check --start-coordinator
```

```bash
# 3) 實際修復：啟服務 + promotion + 輪詢到結束，個別物件失敗就跳過
bash kb385606-mp2policy.sh --action promote --skip-failed
```

```bash
# 4) 連 Bridge Firewall 一起清，全程不問（自動化 / 排程用）
bash kb385606-mp2policy.sh --action promote --skip-failed --remove-bridge-fw --yes
```

```bash
# 5) 從別台 Linux 遠端跑
NSX_PASSWORD='<pw>' bash kb385606-mp2policy.sh --host nsx-mgmt.example.local --action check
```

`--help` 有完整參數表。

---

## 從 Windows 遠端跑（PowerShell 版）

```bash
pwsh -File .\Invoke-NsxMp2Policy.ps1 -NsxManager nsx-mgmt.example.local -User admin -Action Check
```

```bash
pwsh -File .\Invoke-NsxMp2Policy.ps1 -NsxManager nsx-mgmt.example.local -Action Promote -SkipFailedResources
```

`-NsxManager` 是必填參數，不給的話 PowerShell 會自己跳出來問；輸入同樣接受 IP / FQDN /
`host:port` / 貼上來的 `https://` URL，不合法會直接擋下。密碼不給則互動式詢問。

支援 `-WhatIf` / `-Confirm`，Windows PowerShell 5.1 與 PowerShell 7+ 都可跑。

---

## KB 步驟 ↔ 腳本步驟對照

| KB 內容 | 腳本步驟 | API |
|---|---|---|
| — | 0 連線 | `GET /api/v1/node` |
| Bridge Firewall：Manager 模式 → Security → Bridge Firewall，有設定就移除 | 1 盤點 / 4 刪除 | `GET /api/v1/firewall/sections`、`DELETE /api/v1/firewall/sections/{id}?cascade=true` |
| 前置：`start service migration-coordinator` | 2 | `GET/POST /api/v1/node/services/migration-coordinator[/status][?action=start]`，API 失敗時退回 `nsxcli -c "start service migration-coordinator"` |
| 取得可 promote 的 MP 物件數量與型別 | 3 | `GET /api/v1/migration/mp-to-policy/stats?pre_promotion=true` |
| Start Objects Promotion | 5 | `POST /api/v1/migration/mp-to-policy`，body `{"skip_failed_resources":…,"mode":"GENERIC"}` |
| 查 migration 狀態摘要 | 6 輪詢 | `GET /api/v1/migration/status-summary`（取 `MP_TO_POLICY_MIGRATION`） |
| 查各物件 migration stats | 7 | `GET /api/v1/migration/mp-to-policy/stats` |
| 查 promotion 歷史 | 7 | `GET /api/v1/migration/mp-policy-promotion/history` |
| Rerun the Upgrade prechecks | exit 0 後自行重跑 | — |

## Exit code

| code | 意義 |
|---|---|
| 0 | 乾淨，可重跑 upgrade prechecks |
| 1 | 仍需處理（有 MP 物件 / Bridge FW，或盤點無法判定） |
| 2 | 執行錯誤（連線、認證、API 失敗、輪詢逾時、缺相依工具） |
| 3 | Promotion 跑完但有物件 promote 失敗 |

每次執行都會寫一份 JSON 報告（shell 版預設 `/var/log/kb385606-<ts>.json`，寫不進去就落在當前目錄；
PowerShell 版在 `reports\`），含所有 API 原始回應，可直接附在 case 或交付文件裡。

## 設計上的取捨

- **預設唯讀。** `--action check` 不動任何東西；連啟動 `migration-coordinator`（算服務狀態變更）
  都要明確加 `--start-coordinator`。
- **刪除永不自動。** Bridge firewall section 的刪除要 `--remove-bridge-fw`，且逐一問 y/N，
  要無人值守才加 `--yes`。
- **密碼不進 process list。** 走 0600 的暫存 netrc 給 curl，離開時 `trap` 清掉；
  不用 `curl -u user:pass`（`ps` 看得到）。
- **Bridge FW 判定方式**：列出 MP firewall sections，取 `section_type = LAYER2`；「非預設 section」
  或「預設 section 但 `rule_count > 0`」才視為需移除。KB 沒給精確判定條件，這裡採保守列舉、
  由人確認再刪。
- **盤點不到 ≠ 乾淨。** `migration-coordinator` 沒跑時 stats 端點回 HTTP 500，腳本判
  `INDETERMINATE` 並 exit 1，不會誤報「通過」；promote 模式下也會拒絕在不明狀態下開始 promotion。

## 實測狀態

在一套 nested lab 的 NSX **9.1.0.0.25318225** 上跑過 shell 版與 PowerShell 版的
check 模式，行為一致：

- 連線 / 版本偵測正常
- MP firewall section API 已於 9.x 移除（HTTP 404）→ 正確降級為 WARN 並略過
- `migration-coordinator` 為 `stopped` → 盤點端點 HTTP 500 → 正確判 `INDETERMINATE`，exit 1
- JSON 報告輸出格式正確

**尚未驗證**：`--action promote` 的實際 promotion 路徑（`POST /api/v1/migration/mp-to-policy` 與
輪詢、覆核），因為這台 lab 已經是 9.1、沒有殘留 MP 物件可測。要完整驗證需要一套升級前的
NSX 4.x 環境。步驟 3 / 6 / 7 的回應解析是照 KB 所列的 response 範例寫的。

---

# KB 319975 → script（快速用法）

**KB**: Installing or upgrading NSX on an ESXi host fails because of a stale host entry
([319975](https://knowledge.broadcom.com/external/article/319975))

ESXi 主機直接從 vCenter 移除、沒先移除 NSX → NSX DB / search index 留下殘留，
同名或同 IP 的主機加不回來（`Node with same ip already exists`、`Discovered node ... is already prepared`、
`Failed to get Host status for upgrade unit`）。根本修正在 NSX 4.2.3 / 9.0.1。

在自己的機器上跑，只需要 Python 3.8+（`resync` 要 `paramiko`）：

```bash
cd kb319975-stale-host

# 1. 診斷：五個來源（Manager API / Policy API / fabric / discovered / search index）一起掃，並告訴你該走哪個 option
python kb319975_stale_host.py -n <nsx-manager> --insecure scan <esxi-host>

# 2. KB option 2：三台 manager 全部 start search resync，等 10 分鐘重掃
python kb319975_stale_host.py -n <nsx-manager> --insecure resync <esxi-host> --yes

# 3. KB option 3/4：force=true&unprepare_host=false 刪掉，每 5 分鐘 poll 到 Object not found
python kb319975_stale_host.py -n <nsx-manager> --insecure delete <esxi-host>          # dry run
python kb319975_stale_host.py -n <nsx-manager> --insecure delete <esxi-host> --yes    # 真刪

# 4. 一次跑完 scan → resync → delete → poll → 重掃
python kb319975_stale_host.py -n <nsx-manager> --insecure cleanup <esxi-host> --with-resync --yes --no-confirm

# 5. KB option 5：開 case 用的 JSON + 清單
python kb319975_stale_host.py -n <nsx-manager> --insecure report <esxi-host>
```

- `<esxi-host>` 可給 display name / FQDN / 短名 / IP / UUID；`-n`、主機、密碼沒給會互動式問，密碼也吃 `NSX_PASSWORD`
- **沒 `--yes` 一律 dry run**；state=`success` 的記錄（看起來還活著）會拒刪，要 `--force-anyway`
- 退出碼：0 乾淨、1 錯誤 / 被安全閘擋、2 還有殘留
- 完整說明、Security-only cluster / vLCM 注意事項見 [`kb319975-stale-host/README.md`](kb319975-stale-host/README.md)
