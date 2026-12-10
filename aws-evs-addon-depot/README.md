# Amazon EVS 自訂附加元件 depot → 加進 vLCM

**來源**: AWS 文件 [存取 Amazon EVS 自訂附加元件儲存庫](https://docs.aws.amazon.com/zh_tw/evs/latest/userguide/addon-depot.html)
（[English](https://docs.aws.amazon.com/evs/latest/userguide/addon-depot.html)；中文頁是機器翻譯，以英文版為準）

Amazon EVS 提供一個放 EVS 自訂 add-on 的 depot。做法只有兩步：用 AWS CLI 拿到帶 token 的 depot URL，
再把它加成 vSphere Lifecycle Manager（vLCM）的下載來源，同步後 add-on 就會出現在映像可選的元件裡。

> 這頁照 AWS 文件整理，**沒有在 EVS 環境實測**。「AWS 文件有寫的」與「我補的」分開標示。

## 前置條件（AWS 文件）

- EVS 環境狀態是 `CREATED`。
- 呼叫的 IAM 身分有 `evs:GetDepotUrl` 權限。
- vSphere 使用者有 `VMware vSphere Lifecycle Manager > Configure` 權限。
- 目前沒有主控台介面，只能用 AWS CLI 或 API。

## 1. 拿 depot URL（AWS 文件）

```bash
aws evs get-depot-url --environment-id env-abcde12345
```

回應：

```json
{
    "depotUrl": "https://example.cloudfront.net/<token>/depot/vmw-depot-index.xml",
    "token": "<authentication-token>"
}
```

- token 在建立環境時就自動配好，這個呼叫只是把含 token 的 URL 取回來。
- token **放在 URL 路徑裡**，沒有另外的帳密。整條 URL 就是憑證：不要貼進工單、聊天、截圖或 repo。
- token 不會自己過期，一直有效到你用 `--rotate` 換掉為止。

不知道 environment id 時（補充，非該頁內容）：

```bash
aws evs list-environments
```

## 2. 加進 vLCM

AWS 文件只寫三步：登入 vSphere Client → 進 vSphere Lifecycle Manager → 把 depot URL 加成新的下載來源，
細節指到 Broadcom 文件 [Add a New Download Source](https://techdocs.broadcom.com/us/en/vmware-cis/vsphere/vsphere/8-0/managing-host-and-cluster-lifecycle/working-with-vsphere-lifecycle-manager-depots/add-a-new-download-source.html)。

### UI（補充，vSphere 8 的選單路徑）

1. vSphere Client → 選單 **Lifecycle Manager**
2. **Settings** → **Administration** → **Patch Setup**
3. **NEW** → 貼上 `depotUrl`（到 `vmw-depot-index.xml` 為止的完整 URL）→ 儲存
4. **Actions** → **Sync Updates**，等同步工作完成
5. 到叢集的 **Updates** → **Image** → **Edit**，在 Components / Vendor Addon 裡就選得到 EVS 的 add-on

### API（補充，vCenter REST，未在 EVS 實測）

```bash
VC=<vcenter-fqdn>
SID=$(curl -sk -X POST -u '<user>' https://$VC/api/session | tr -d '"')
```

新增 online depot：

```bash
curl -sk -X POST https://$VC/api/esx/settings/depots/online \
  -H "vmware-api-session-id: $SID" -H 'Content-Type: application/json' \
  -d '{"location":"<depotUrl>","description":"Amazon EVS add-on depot","enabled":true}'
```

同步：

```bash
curl -sk -X POST "https://$VC/api/esx/settings/depots?action=sync&vmw-task=true" \
  -H "vmware-api-session-id: $SID"
```

確認有加進去：

```bash
curl -sk https://$VC/api/esx/settings/depots/online -H "vmware-api-session-id: $SID"
```

## 3. 輪換 token（AWS 文件，選用）

```bash
aws evs get-depot-url --environment-id env-abcde12345 --rotate
```

- 輪換後，先前發出的 URL **5 分鐘內失效**。
- vLCM 裡的下載來源要改成新的 URL，否則之後同步會失敗。
- 懷疑 URL 外流（貼到不該貼的地方）就輪換。

## 要注意的

- vCenter 要連得到那個 depot 網域（範例是 `*.cloudfront.net`，HTTPS 443）。該頁沒有寫網路路徑、proxy、DNS 的需求；
  vCenter 沒有對外連線時要先解決這一段。
- 該頁只提到 vLCM，沒有提到 SDDC Manager 或 VCF Operations 的 depot 設定 —— 這個 depot 只放 EVS add-on，
  不是 VCF 的 software depot，不要拿去設成 SDDC Manager / Fleet 的 depot。
- 該頁沒有支援版本、配額、疑難排解的段落。同步失敗先查：URL 是否已被輪換、vCenter 對外連線、
  vCenter 的 `/var/log/vmware/vmware-updatemgr/vum-server/vmware-vum-server.log`。
