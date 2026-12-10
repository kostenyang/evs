# VCF 9.1 Fleet Depot Service（FDS）：從 depot 拿 binary / ISO、看快取、清快取

**KB**: [444900 — Clearing the bundle cache on VCF 9.1 Fleet Depot Service](https://knowledge.broadcom.com/external/article/444900)

VCF 9.1 的 Software Depot（Fleet Depot Service）跑在 VCF Management Services 上：namespace `vcf-fleet-depot`、
pod `depot-service-*`、container `file-server`（nginx「content-gateway」+ proxy cache，快取目錄 `/data/proxy_cache`）。
SDDC Manager、vCenter vLCM 都是向它要檔，它再去上游（online depot 或你設定的 offline depot）拿，並把檔案快取起來。

這頁整理三件事：

1. 經 gateway 直接下載 binary（例如 vCenter ISO）
2. 登入節點，從快取把檔案取出來（不回上游）
3. KB 444900 的清快取腳本實際做了什麼

> 第 1、2 段不是 KB 記載的官方程序，是 lab（VCF 9.1.1）實測的做法；KB 444900 只講清快取。
> 第 2 段的路徑與檔名規則 2026-11 在 lab 驗過（取出的 ISO sha256 與型錄一致）；
> 用 Content-Length 算 header 長度那幾行只用合成檔測過，動手前照步驟做大小與 sha256 檢查。

下面的 `<fleet-fqdn>` = Fleet（VCF Management Services）的 FQDN，`<node>` = VCF services runtime 節點。

---

## 1. 經 gateway 下載

URL 規則（KB 444900、KB 443035 的 log 也是這個路徑）：

```
https://<fleet-fqdn>/depot-service/content-gateway/PROD/COMP/<COMPONENT>/<檔名>
```

查檔名、大小、sha256 — 抓型錄：

```bash
curl -k -s -o catalog.json https://<fleet-fqdn>/depot-service/content-gateway/PROD/metadata/productVersionCatalog/v1/productVersionCatalog.json
```

```bash
python3 -c "import json;[print(b) for p in json.load(open('catalog.json'))['patches']['VCENTER'] for x in p['artifacts']['bundles'] if x['type']=='INSTALL' for b in x['binaries']]"
```

只探測、不讓它進快取：

```bash
curl -k -s -o /dev/null -r 0-1023 -H 'Cache-Control: no-cache' -w '%{http_code} %{size_download}\n' https://<fleet-fqdn>/depot-service/content-gateway/PROD/COMP/VCENTER/<檔名>.iso
```

下載並驗證：

```bash
curl -k -O https://<fleet-fqdn>/depot-service/content-gateway/PROD/COMP/VCENTER/<檔名>.iso
sha256sum <檔名>.iso
```

注意：

- 第一次抓會把整顆檔存進 depot 的快取（HEAD 也會被轉成 GET 回上游）。只想看看就加 `Cache-Control: no-cache`。
- 快取還沒有該檔（MISS）時 `Range` 會被拿掉，回的是整顆；HIT 之後 `Range` 才有效。
- Offline depot 而且上游 web server 有開目錄列表時，瀏覽器開 `…/PROD/COMP/<COMPONENT>/` 可以直接看到檔案清單。
- Online depot 沒有目錄列表，要給完整檔名；回 `Invalid file path provided`（403）= 檔名錯或打到目錄。
- `/depot-service/ui/` 是 VCF Operations 的外掛頁面，沒有下載功能。

---

## 2. 登入節點，從快取取出檔案

快取裡只有「被要過」的檔。沒有的話先用第 1 段抓一次。

### 2.1 登入、找 pod 在哪一台

```bash
ssh vmware-system-user@<node>
```

```bash
sudo su
export KUBECONFIG=/etc/kubernetes/admin.conf
kubectl get pod -n vcf-fleet-depot -o wide
```

`NODE` 欄就是掛著快取磁碟的那一台（PV 是 RWO，只掛在跑 pod 的節點）。不是現在這台就改登那一台。

### 2.2 算快取檔名、找到檔案

nginx 的快取檔名 = cache key 的 md5；cache key = `GET` + 完整 URI（KB 444900 的 log 也看得到 `cache_key=`）。

```bash
KEY='GET/depot-service/content-gateway/PROD/COMP/VCENTER/<檔名>.iso'
M=$(printf '%s' "$KEY" | md5sum | cut -d' ' -f1)
F=$(ls /var/lib/kubelet/pods/*/volumes/kubernetes.io~csi/*/mount/data/proxy_cache/${M: -1}/${M: -3:2}/$M)
ls -l "$F"
```

目錄兩層：第一層 = md5 最後 1 碼，第二層 = md5 倒數第 3–2 碼。`ls` 找不到 = 這顆不在快取。

### 2.3 切掉 nginx header

快取檔 = nginx 自己的 header（含 `KEY:` 與上游的 HTTP 回應標頭）+ 原檔。header 長度每個檔不同，
用「檔案大小 − Content-Length」算：

```bash
export LC_ALL=C
CL=$(head -c 8192 "$F" | grep -a -i -m1 '^Content-Length:' | tr -dc '0-9')
OFF=$(( $(stat -c %s "$F") - CL ))
echo "content-length=$CL header=$OFF"
tail -c +$((OFF-3)) "$F" | head -c 4 | od -An -c
```

檢查兩件事再往下：`content-length` 等於型錄的 size；最後一行印出 `\r \n \r \n`（header 的結尾）。

### 2.4 驗證、取出

```bash
tail -c +$((OFF+1)) "$F" | sha256sum
```

sha256 與型錄一致後：

```bash
tail -c +$((OFF+1)) "$F" > /<有空間的路徑>/<檔名>.iso
```

注意：

- 節點的 `/tmp` 是記憶體檔案系統，放不下 ISO，輸出到別的路徑或直接經 ssh 串流到別台。
- 以上全是讀取，不動快取。
- 在 container 裡（`kubectl exec … -c file-server`）連 root 都讀不到 `/data/proxy_cache` 底下的子目錄
  （`nobody:nogroup`、700）。不要為了讀檔去 `chown`，nginx 會因此讀不到自己的快取；走節點上的 kubelet 路徑即可。

---

## 3. KB 444900 的清快取腳本

症狀（節錄自 KB）：從 VCF Operations 下載 binary 失敗，
`LcmException: Patch file … has a checksum of <id>, which does not match the expected checksum <id>`；
原因是 depot 快取裡留著不完整或損壞的檔。腳本註解另外提到：切換 depot 模式（online → offline）後內容不更新也適用。

腳本 `cleanup_fds_depot_cache.sh` 是 KB 的附件，請從 KB 頁面下載，這裡不放。讀過內容後的重點：

| 項目 | 內容 |
|---|---|
| 登入方式 | 帶 `--vmsp-node-host <node>` 時，用 `sshpass` 以 `vmware-system-user` 把腳本 scp 到節點 `/tmp`，`sudo -S su` 執行，跑完刪除 |
| 在節點上做的事 | `KUBECONFIG=/etc/kubernetes/admin.conf` → 找 `vcf-fleet-depot` 的 `depot-service-*` pod → `kubectl exec -c file-server` |
| 清除範圍 | `/data/proxy_cache` **整個清空**（逐層 `chown root:root` 後 `find … -mindepth 1 -delete`），最後把最上層擁有者改回去 |
| 確認提示 | 除了問 SSH 密碼之外沒有；一跑就清 |

用之前要知道：

- **不能只清某一顆。** 清完之後所有 binary 下次被要到時都要重新向上游拿，升級前清要把這段時間算進去。
- **要從快取取檔（第 2 段）就不要先跑它。**
- 帶 `--vmsp-node-host` 時密碼會以 `sshpass -p` 與 `echo … | sudo -S` 的形式出現在行程清單，並關閉 host key 檢查。
  比較乾淨的做法：自己 SSH 進節點、`sudo su`，把腳本放上去後**不帶參數**直接跑。
- KB 的步驟是從 SDDC Manager（`vcf` 登入後 `su`）執行；VVF 則是從 vCenter 以 root 執行。

只想先看快取現況、不清：

```bash
kubectl exec -n vcf-fleet-depot <depot-service pod> -c file-server -- ls -l /data/proxy_cache/
```

看某個檔是 HIT 還是 MISS（log 在 pod 重啟後就沒了）：

```bash
kubectl logs -n vcf-fleet-depot <depot-service pod> -c file-server | grep cache_status
```

---

## 相關 KB

| KB | 內容 |
|---|---|
| [444900](https://knowledge.broadcom.com/external/article/444900) | 清 FDS 快取（本頁） |
| [443035](https://knowledge.broadcom.com/external/article/443035) | SDDC Manager 下載 ESXi 升級映像失敗：`lcm.depot.adapter.remote.v2.rootDir` 被改錯，應為 `/PROD` |
| [439193](https://knowledge.broadcom.com/external/article/439193) | Offline depot 憑證沒有 SAN → 同步型錄 502 |
| [441415](https://knowledge.broadcom.com/external/article/441415) | 本地 depot（IIS 等）逾時太短 → 大檔下載 SocketTimeoutException |
