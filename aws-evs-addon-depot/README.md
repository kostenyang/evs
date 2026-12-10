# Amazon EVS 自訂附加元件 depot → 加進 vLCM

**來源**: AWS 文件 [存取 Amazon EVS 自訂附加元件儲存庫](https://docs.aws.amazon.com/zh_tw/evs/latest/userguide/addon-depot.html)
（[English](https://docs.aws.amazon.com/evs/latest/userguide/addon-depot.html)；中文頁是機器翻譯，以英文版為準）

Amazon EVS 提供一個放 EVS 自訂 add-on 的 depot。做法只有兩步：用 AWS CLI 拿到帶 token 的 depot URL，
再把它加成 vSphere Lifecycle Manager（vLCM）的下載來源，同步後 add-on 就會出現在映像可選的元件裡。

> 第 1 步（`get-depot-url`）與下載 depot 內容在 2026-12-10 用真實環境驗過；
> 加進 vLCM（UI / API）與輪換 **沒有實測**。「AWS 文件有寫的」與「補充」分開標示。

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

## 4. 實際抓到的 depot 長什麼樣（2026-12-10，台北區域 `ap-east-2`）

AWS 文件的範例 URL 是 `…/<token>/depot/vmw-depot-index.xml`，實際 CLI 回的多一層 `addon-main`：

```
https://<id>.cloudfront.net/<token>/depot/addon-main/vmw-depot-index.xml
```

以 CLI 回的為準。從終端機複製 JSON 時小心結尾的引號被帶進去（變成 `…xml%22` 會 404）。
別的區域在東京的 shell 也能查，加 `--region <區域代碼>` 即可；台北是 opt-in 區域，帳號要先啟用。

結構（標準的 vLCM online depot，整包只有 12 個檔、約 278 KB）：

```
vmw-depot-index.xml                                  vendor = Amazon Web Services (AWS)
addon/AWS/AWS-addon-index.xml                        列出 6 個 ESXi 版本的 metadata
addon/AWS/AWS-ESXi-{8.0.0,8.0.1,8.0.2,8.0.3,9.0,9.1}-Addon-cumulative_metadata.zip   6 個內容相同
addon/AWS/vib20/ena/AWS_bootbank_ena_2.0.0.3-1OEM.800.1.0.20143090.vib
addon/AWS/vib20/ena/AWS_bootbank_ena_2.0.0.7-1OEM.803.0.0.24022510.vib
addon/AWS/vib20/aws-evs-net/AWS_bootbank_aws-evs-net_1.0.10-1OEM.801.0.0.21495797.vib
addon/AWS/vib20/evsnet/AWS_bootbank_evsnet_1.1.12-1OEM.802.0.0.22380479.vib
```

裡面有兩版 add-on：

| Add-on | 發布日 | 支援的 base image | 元件 | acceptance |
|---|---|---|---|---|
| `Amazon-EVS-Custom-Addon 803.1.0.3-1` | 2025-07-30 | 8.0.3 | Amazon-ENA 2.0.0.3、aws-evs-net-component 1.0.10 | partner |
| `Amazon-EVS-Custom-Addon 803.2.0.0-1` | 2026-05-21 | 8.0.3、9.0、9.1 | Amazon-ENA 2.0.0.7、evsnet-component 1.1.12（移除 aws-evs-net-component） | accepted |

升到 ESX 9.0 / 9.1 的映像只能選 `803.2.0.0-1`。

當時抓到的 sha256（對照用；AWS 更新 depot 後會變）：

```
13ae7e661d5c383b4ac246ecf1900c7d148e5c42313440276629f65dfbf80a54  vmw-depot-index.xml
680cd48a53c9137833e38dbb32e3e0b9ca765ce1a4f27e68656fcc9b6608932e  addon/AWS/AWS-addon-index.xml
26a8ad4a94bf6200e79539cda204e3a0a73bd41981bbfd8cbefe80cf16cbb655  addon/AWS/AWS-ESXi-*-Addon-cumulative_metadata.zip
10e1832329475c1251e2dce4963df1972ec1ae8f27acff44c7d1203d9f9421b3  AWS_bootbank_aws-evs-net_1.0.10-1OEM.801.0.0.21495797.vib
b2fdda31ca2f0e59cc5173ef8b9759b19ce0390592ec1e9a12aff14d7fd01018  AWS_bootbank_ena_2.0.0.3-1OEM.800.1.0.20143090.vib
539377045cf54963ff4dfb7856076bcf4dc9a1f7b870e75155b66a478ef86c5f  AWS_bootbank_ena_2.0.0.7-1OEM.803.0.0.24022510.vib
524a8b1b181a49ae380a7c31f7be9b3bdae5700eef36d4008158988a4de19885  AWS_bootbank_evsnet_1.1.12-1OEM.802.0.0.22380479.vib
```

## 5. 把整個 depot 抓到本機：`mirror_depot.py`

vCenter 連不到 CloudFront、或想先看 depot 裡有什麼時用。只需要 Python 3 標準函式庫。
這個 repo **不放** depot 的檔案（VIB 是 AWS 憑 token 發給各環境的），要用請拿自己環境的 URL 抓。

把 `depotUrl` 存成一個檔（URL 含 token，所以用檔案傳、不放在指令列；腳本的輸出也不會印出 token）：

```bash
aws evs get-depot-url --environment-id <env-id> --region <region> --query depotUrl --output text > depot-url.txt
```

先列出檔案與大小，不下載：

```bash
python -I mirror_depot.py depot-url.txt ./evs-addon-depot
```

確認後下載（保留 depot 的目錄結構，每個檔印出大小與 sha256 前 16 碼）：

```bash
python -I mirror_depot.py depot-url.txt ./evs-addon-depot --get
```

用完把 `depot-url.txt` 刪掉。

抓下來的是 **online depot 的目錄結構，不是 offline bundle zip**：vLCM 的 Import Updates 只收 zip，這包不能直接匯入。
要給連不到外網的 vCenter 用，把這個目錄原樣放到內部 HTTP(S) server，再把
`http(s)://<server>/<路徑>/vmw-depot-index.xml` 加成 vLCM 的下載來源。

實測範圍：2026-12-10 用台北區域一個環境的 URL 跑過（12 個檔、大小與伺服器回報一致）。
沒有驗 VIB 簽章；「放到內部 HTTP server 再給 vLCM 同步」這一段沒有實測。

## 要注意的

- vCenter 要連得到那個 depot 網域（範例是 `*.cloudfront.net`，HTTPS 443）。該頁沒有寫網路路徑、proxy、DNS 的需求；
  vCenter 沒有對外連線時要先解決這一段。
- 該頁只提到 vLCM，沒有提到 SDDC Manager 或 VCF Operations 的 depot 設定 —— 這個 depot 只放 EVS add-on，
  不是 VCF 的 software depot，不要拿去設成 SDDC Manager / Fleet 的 depot。
- 該頁沒有支援版本、配額、疑難排解的段落。同步失敗先查：URL 是否已被輪換、vCenter 對外連線、
  vCenter 的 `/var/log/vmware/vmware-updatemgr/vum-server/vmware-vum-server.log`。
