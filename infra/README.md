# infra

建立 GCP 資源的 `gcloud` 指令（SPEC §12）。在自己的 GCP 帳號執行；金鑰以互動方式輸入，不寫進任何檔案。

整體順序：

1. **建立 GCP 資源**（本節）：API、Artifact Registry、Secret、GCS bucket、service account、Cloud Build trigger。
2. **第一次部署**：把程式推到 GitHub 的 `main`，Cloud Build 自動測試、build、部署 Cloud Run 服務。
3. **M2：Cloud Run Job 與排程**：用第一次部署的 image 建立 daily、backfill，跑一次回補。
4. **自訂網域**：把 `cara.tw` 接上服務。

## 建立 GCP 資源（專案 `stock-market-heat`）

### 0. 事前準備

- 已建立 GCP 專案 `stock-market-heat`，並綁定帳單帳戶。
- 本機安裝 [Google Cloud CLI](https://cloud.google.com/sdk/docs/install)，然後登入：

```bash
gcloud auth login
```

```bash
gcloud config set project stock-market-heat
```

確認帳單已綁定（`billingEnabled: true`）：

```bash
gcloud billing projects describe stock-market-heat
```

建議到 Console 的 **Billing → Budgets & alerts** 設定每月預算（例如 10 美元），超過 50%／90%／100% 寄信通知。預算只會提醒，不會自動停用服務。

### 1. 共用變數

之後每一節的指令都會用到這些變數。**每次開新的終端機都要先執行一次**：

```bash
PROJECT_ID=stock-market-heat
REGION=asia-east1
SNAPSHOT_BUCKET=stock-market-heat-snapshots
GEMINI_MODEL=gemini-3.1-flash-lite
RUN_SA=stock-market-heat-run@$PROJECT_ID.iam.gserviceaccount.com
JOB_SA=stock-market-heat-job@$PROJECT_ID.iam.gserviceaccount.com
SCHEDULER_SA=stock-market-heat-scheduler@$PROJECT_ID.iam.gserviceaccount.com
BUILD_SA=stock-market-heat-build@$PROJECT_ID.iam.gserviceaccount.com
```

bucket 名稱全世界不能重複。如果第 4 步建立時說名稱已被使用，就換一個（例如 `stock-market-heat-snapshots-cara`），並把 `SNAPSHOT_BUCKET` 改成同一個名稱。

### 2. 啟用 API

```bash
gcloud services enable run.googleapis.com cloudbuild.googleapis.com artifactregistry.googleapis.com \
  secretmanager.googleapis.com cloudscheduler.googleapis.com storage.googleapis.com iam.googleapis.com
```

### 3. Artifact Registry

放 Docker image 的地方（名稱要和 `cloudbuild.yaml` 的 `_REPO` 一致）：

```bash
gcloud artifacts repositories create stock-market-heat --repository-format=docker --location=$REGION
```

### 4. GCS bucket

存每日快照（SPEC §7.2）。`raw/` 的原始回應保留 180 天後自動刪除（SPEC §12.1）：

```bash
gcloud storage buckets create gs://$SNAPSHOT_BUCKET --location=$REGION --uniform-bucket-level-access
```

```bash
cat > /tmp/stock-market-heat-lifecycle.json <<'JSON'
{"rule": [{"action": {"type": "Delete"}, "condition": {"age": 180, "matchesPrefix": ["raw/"]}}]}
JSON
```

```bash
gcloud storage buckets update gs://$SNAPSHOT_BUCKET --lifecycle-file=/tmp/stock-market-heat-lifecycle.json
```

### 5. Secret Manager

金鑰只放在 Secret Manager，不寫進任何檔案（SPEC §11.4）。下面的指令會提示你貼上金鑰，輸入時畫面不會顯示，也不會留在 shell 歷史紀錄裡：

```bash
read -rsp 'FUGLE_API_KEY: ' KEY && echo && printf %s "$KEY" | gcloud secrets create FUGLE_API_KEY --data-file=-; unset KEY
```

```bash
read -rsp 'GEMINI_API_KEY: ' KEY && echo && printf %s "$KEY" | gcloud secrets create GEMINI_API_KEY --data-file=-; unset KEY
```

之後要換金鑰，用 `gcloud secrets versions add`（同樣用 `--data-file=-`），服務重新部署後就會用到新版本。

### 6. Service account 與權限

依 SPEC §12.1 分成四個帳號，各自只拿需要的權限：

| 帳號 | 用途 | 權限 |
|---|---|---|
| `stock-market-heat-run` | Cloud Run 服務 | 讀 GCS、讀 Secret |
| `stock-market-heat-job` | daily／backfill Job | 讀寫 GCS、讀 Secret |
| `stock-market-heat-scheduler` | Cloud Scheduler | 觸發 Job |
| `stock-market-heat-build` | Cloud Build trigger | 推 image、部署服務、更新 Job |

```bash
for name in run job scheduler build; do
  gcloud iam service-accounts create stock-market-heat-$name --display-name="stock-market-heat $name"
done
```

服務與 Job 讀寫 bucket：

```bash
gcloud storage buckets add-iam-policy-binding gs://$SNAPSHOT_BUCKET --member=serviceAccount:$RUN_SA --role=roles/storage.objectViewer
```

```bash
gcloud storage buckets add-iam-policy-binding gs://$SNAPSHOT_BUCKET --member=serviceAccount:$JOB_SA --role=roles/storage.objectAdmin
```

服務與 Job 讀取兩把金鑰：

```bash
for secret in FUGLE_API_KEY GEMINI_API_KEY; do
  for sa in $RUN_SA $JOB_SA; do
    gcloud secrets add-iam-policy-binding $secret --member=serviceAccount:$sa --role=roles/secretmanager.secretAccessor
  done
done
```

Cloud Build 用的帳號：推 image、部署服務與 Job、寫 log：

```bash
for role in roles/run.admin roles/artifactregistry.writer roles/logging.logWriter; do
  gcloud projects add-iam-policy-binding $PROJECT_ID --member=serviceAccount:$BUILD_SA --role=$role
done
```

部署時要「以服務／Job 的帳號身分」執行，所以 build 帳號要能使用這兩個帳號：

```bash
for sa in $RUN_SA $JOB_SA; do
  gcloud iam service-accounts add-iam-policy-binding $sa --member=serviceAccount:$BUILD_SA --role=roles/iam.serviceAccountUser
done
```

Scheduler 觸發 Job 的權限，在 M2 建立 Job 之後再設定（見下方）。

### 7. Cloud Build trigger

**前提**：GitHub 上已經有 `stock-market-heat` 這個 repo，而且程式已推到 `main`。

第一次要在 Console 連接 GitHub（需要在瀏覽器授權 Cloud Build 的 GitHub App，gcloud 無法代做）：

1. Console → **Cloud Build → Triggers**，區域選 **global**。
2. **Connect repository** → 選 **GitHub (Cloud Build GitHub App)** → 依畫面授權。
3. 選擇 `stock-market-heat` 這個 repo → **Connect**（先不要建立 trigger，下面用指令建）。

接著建立 trigger。把 `GITHUB_OWNER` 換成你的 GitHub 帳號或組織名稱：

```bash
GITHUB_OWNER=你的GitHub帳號
```

```bash
gcloud builds triggers create github --name=stock-market-heat-main \
  --repo-owner=$GITHUB_OWNER --repo-name=stock-market-heat --branch-pattern='^main$' \
  --build-config=cloudbuild.yaml \
  --service-account=projects/$PROJECT_ID/serviceAccounts/$BUILD_SA \
  --substitutions=_SNAPSHOT_BUCKET=$SNAPSHOT_BUCKET,_GEMINI_MODEL=$GEMINI_MODEL,_PUBLIC_ORIGIN=https://cara.tw
```

`_PUBLIC_ORIGIN` 先填正式網域：在 `cara.tw` 接上之前，AI 功能從 `*.run.app` 網址打開會回 403，其他功能不受影響。想先用 `*.run.app` 測 AI，就暫時填那個網址（第一次部署後才會知道），接好網域後再改回來。

### 8. 第一次部署

推一個 commit 到 `main`，或手動執行 trigger：

```bash
gcloud builds triggers run stock-market-heat-main --branch=main
```

在 Console 的 **Cloud Build → History** 看進度，約 10 分鐘。這時 daily／backfill Job 還沒建立，`update-jobs` 這一步會顯示「還沒建立，跳過」，是正常的。

完成後取得服務網址並確認：

```bash
gcloud run services describe stock-market-heat --region=$REGION --format='value(status.url)'
```

```bash
curl -s "$(gcloud run services describe stock-market-heat --region=$REGION --format='value(status.url)')/health"
```

這時還沒有快照，首頁會顯示「資料尚未準備好」，跑完下一節的回補就會有資料。

## M2：Cloud Run Job 與排程

沿用最上面「共用變數」那一節的變數。Job 要用和服務**同一個 image**，從第一次部署的服務讀出來：

```bash
IMAGE=$(gcloud run services describe stock-market-heat --region=$REGION --format='value(spec.template.spec.containers[0].image)')
```

```bash
echo $IMAGE
```

建立兩個 Job（和服務共用同一個 image，只換 command）：

```bash
gcloud run jobs create stock-market-heat-daily \
  --image=$IMAGE --region=$REGION --service-account=$JOB_SA \
  --command=python --args=-m,app.market.jobs.daily \
  --task-timeout=15m --max-retries=1 --memory=1Gi \
  --set-env-vars=SNAPSHOT_BUCKET=$SNAPSHOT_BUCKET,GEMINI_MODEL=$GEMINI_MODEL \
  --set-secrets=FUGLE_API_KEY=FUGLE_API_KEY:latest,GEMINI_API_KEY=GEMINI_API_KEY:latest
```

```bash
gcloud run jobs create stock-market-heat-backfill \
  --image=$IMAGE --region=$REGION --service-account=$JOB_SA \
  --command=python --args=-m,app.market.jobs.backfill \
  --task-timeout=2h --max-retries=0 --memory=2Gi \
  --set-env-vars=SNAPSHOT_BUCKET=$SNAPSHOT_BUCKET \
  --set-secrets=FUGLE_API_KEY=FUGLE_API_KEY:latest
```

Scheduler 觸發 daily Job 的權限：

```bash
gcloud run jobs add-iam-policy-binding stock-market-heat-daily --region=$REGION \
  --member=serviceAccount:$SCHEDULER_SA --role=roles/run.invoker
```

排程：週一至週五 13:00、週二至週六 07:00（Asia/Taipei）觸發 daily（SPEC §7.6）。18:00、21:00 的排程已於 2026/12/16 暫停（`gcloud scheduler jobs pause`），下面建立時的設定保留作為紀錄，恢復用 `gcloud scheduler jobs resume`。上市、上櫃的資料日期要相同才會產生快照。依 SPEC §7.6 的實測，櫃買當天傍晚就更新；證交所當天 21:00 還沒有當天資料，隔天 07:00 的檢查已經有，確切的更新時間沒有量到。因此 13:00–16:00 每小時、18:00、21:00 與隔天 07:00 都可能成功產生快照，已成功的不會重做。如果快照已經存在、而它的市場解讀還沒成功，這幾次會改為只重新產生解讀（`ai_retried`，見 SPEC §7.1）。

```bash
gcloud scheduler jobs create http stock-market-heat-daily \
  --location=$REGION --schedule="0 18,21 * * 1-5" --time-zone="Asia/Taipei" \
  --uri="https://run.googleapis.com/v2/projects/$PROJECT_ID/locations/$REGION/jobs/stock-market-heat-daily:run" \
  --http-method=POST --oauth-service-account-email=$SCHEDULER_SA
```

```bash
gcloud scheduler jobs create http stock-market-heat-daily-morning \
  --location=$REGION --schedule="0 7 * * 2-6" --time-zone="Asia/Taipei" \
  --uri="https://run.googleapis.com/v2/projects/$PROJECT_ID/locations/$REGION/jobs/stock-market-heat-daily:run" \
  --http-method=POST --oauth-service-account-email=$SCHEDULER_SA
```

```bash
gcloud scheduler jobs create http stock-market-heat-daily-afternoon \
  --location=$REGION --schedule="0 13 * * 1-5" --time-zone="Asia/Taipei" \
  --uri="https://run.googleapis.com/v2/projects/$PROJECT_ID/locations/$REGION/jobs/stock-market-heat-daily:run" \
  --http-method=POST --oauth-service-account-email=$SCHEDULER_SA
```

backfill 最後要把約 2,350 檔、約 1 年的 K 線一起算成快照，預設的 512 MiB 記憶體不夠（會 OOM），所以設成 2 GiB；daily 也要讀最近 260 個交易日（約一年）的日資料算指標，設成 1 GiB。

上線前執行一次回補（約 2,350 檔、每 1.1 秒 1 次，約 45 分鐘；中斷後重跑會從 checkpoint 接著做），完成後再跑一次 daily：

```bash
gcloud run jobs execute stock-market-heat-backfill --region=$REGION --wait
```

```bash
gcloud run jobs execute stock-market-heat-daily --region=$REGION --wait
```

本機可以直接跑同一支程式，資料寫到 `backend/.data`：

```bash
cd backend && .venv/bin/python -m app.market.jobs.daily --allow-past
```

### 探測 Job：記錄證交所與櫃買的更新時間

`stock-market-heat-probe` 每 30 分鐘（全天）跑一次 `app.market.jobs.exchange_probe`，讀證交所與櫃買的日資料，印出一行 JSON（資料日期與 Last-Modified，台北時間）。它不呼叫富果或 Gemini、不寫 GCS、不讀 Secret，只用來量更新時間（SPEC §7.6）。Image 用上面的 `$IMAGE`，要已經部署過含 `exchange_probe` 模組的版本；之後 `cloudbuild.yaml` 的 `update-jobs` 會在每次部署時更新它。

```bash
gcloud run jobs create stock-market-heat-probe \
  --image=$IMAGE --region=$REGION --service-account=$JOB_SA \
  --command=python --args=-m,app.market.jobs.exchange_probe \
  --task-timeout=5m --max-retries=0 --memory=512Mi
```

Scheduler 要能觸發這個 Job，要先給 Scheduler 的服務帳號 `run.invoker`（只給這個 Job，和 daily 一樣）；沒有的話觸發會回 `PERMISSION_DENIED`（code 7）：

```bash
gcloud run jobs add-iam-policy-binding stock-market-heat-probe --region=$REGION \
  --member=serviceAccount:$SCHEDULER_SA --role=roles/run.invoker
```

```bash
gcloud scheduler jobs create http stock-market-heat-probe \
  --location=$REGION --schedule="*/30 * * * *" --time-zone="Asia/Taipei" \
  --uri="https://run.googleapis.com/v2/projects/$PROJECT_ID/locations/$REGION/jobs/stock-market-heat-probe:run" \
  --http-method=POST --oauth-service-account-email=$SCHEDULER_SA
```

看結果（Cloud Logging，每次執行一行 JSON）：

```bash
gcloud logging read 'resource.type="cloud_run_job" AND resource.labels.job_name="stock-market-heat-probe" AND logName:"stdout"' --project=$PROJECT_ID --limit=20 --format="table(timestamp,jsonPayload.checkedAt,jsonPayload.sources)"
```

## 自訂網域：`cara.tw`

用 **Cloud Run 網域對應**（domain mapping）把 `cara.tw` 接到服務：免費，Google 自動申請與續約 HTTPS 憑證，WebSocket（即時行情）與 SSE（AI 串流）都可以通過。決定的理由見 [ADR 0015](../docs/adr/0015-custom-domain-mapping.md)。

網域對應目前是 Google 的**預覽功能**。如果建立時出現「這個區域不支援」，或之後遇到憑證、穩定性問題，改用下方的「備案：外部應用程式負載平衡器」（約每月 18 美元起）。兩種做法程式碼都不用改。

### 1. 驗證你擁有 `cara.tw`

網域對應要求先在 Google Search Console 驗證網域（用部署服務的同一個 Google 帳號）：

```bash
gcloud domains verify cara.tw
```

指令會打開 Search Console，依畫面在網域商新增一筆 TXT 記錄。驗證完成後確認：

```bash
gcloud domains list-user-verified
```

### 2. 建立網域對應

```bash
gcloud beta run domain-mappings create --service=stock-market-heat --domain=cara.tw --region=$REGION
```

如果回應「不支援這個區域」，跳到下方的備案。

### 3. 在網域商設定 DNS

取得 Google 要你設定的記錄（根網域會是 4 筆 A 和 4 筆 AAAA）：

```bash
gcloud beta run domain-mappings describe --domain=cara.tw --region=$REGION \
  --format='table(status.resourceRecords.type,status.resourceRecords.rrdata)'
```

到 `cara.tw` 的網域商，主機 `@`，**把列出的 A 與 AAAA 記錄全部新增**。原本 `@` 如果有其他 A／AAAA 記錄（例如網域商的停放頁），要先刪掉，否則憑證會申請失敗。

### 4. 讓服務知道自己的網域

`PUBLIC_ORIGIN` 用在 AI 端點的 Origin 檢查，以及 `robots.txt`、`sitemap.xml` 的網址（SPEC §11.5）。**沒設的話上線後所有 AI 功能都會回 403。**

- 照「建立 GCP 資源」第 7 步建立的 trigger 已經是 `_PUBLIC_ORIGIN=https://cara.tw`，不用再改；如果當時暫時填了 `*.run.app` 網址，要改回 `https://cara.tw`。
- 想立刻生效，也可以直接更新服務：

```bash
gcloud run services update stock-market-heat --region=$REGION --update-env-vars=PUBLIC_ORIGIN=https://cara.tw
```

### 5. 等憑證生效並檢查

DNS 生效後，憑證可能要等幾十分鐘到數小時（比負載平衡器慢）。查看狀態，`CertificateProvisioned` 變成 `True` 就完成：

```bash
gcloud beta run domain-mappings describe --domain=cara.tw --region=$REGION \
  --format='table(status.conditions.type,status.conditions.status,status.conditions.message)'
```

完成後確認（HTTP 會自動轉到 HTTPS）：

```bash
curl -sI http://cara.tw | head -3
```

```bash
curl -s https://cara.tw/health
```

```bash
curl -s https://cara.tw/robots.txt
```

再用瀏覽器打開 `https://cara.tw`：首頁有資料、個股頁的 AI 解讀可以用（Origin 正確）、盤中的即時分頁會連上 WebSocket。

### 注意

- 網域對應**不能**把 Cloud Run 的 ingress 限制成只接受網域流量，所以原本的 `*.run.app` 網址仍然可以打開。
- 之後要加 `www.cara.tw`：再建一個網域對應（`--domain=www.cara.tw`），DNS 加一筆 `www` 的 CNAME 指到 `ghs.googlehosted.com.`。

### 備案：外部應用程式負載平衡器

網域對應不能用（區域不支援、憑證一直簽不下來、需要固定 IP 或 Cloud Armor）時改用這個做法。費用：轉送規則約每月 18 美元起，另加流量費。理由見 [ADR 0001](../docs/adr/0001-custom-domain-load-balancer.md)。

改用前先刪掉網域對應，並把 DNS 的 A／AAAA 記錄換成負載平衡器的 IP：

```bash
gcloud beta run domain-mappings delete --domain=cara.tw --region=$REGION
```

#### 1. 啟用 API、保留固定 IP

```bash
gcloud services enable compute.googleapis.com
```

```bash
gcloud compute addresses create stock-market-heat-ip --global --ip-version=IPV4
```

```bash
gcloud compute addresses describe stock-market-heat-ip --global --format='value(address)'
```

#### 2. 在網域商設定 DNS

到 `cara.tw` 的網域商（DNS 管理）新增一筆 **A 記錄**：

| 主機 | 類型 | 值 |
|---|---|---|
| `@`（cara.tw 本身） | A | 上一步拿到的 IP |

如果原本 `@` 已經有其他 A／AAAA 記錄（例如網域商的停放頁），要先刪掉，否則憑證會申請失敗。

#### 3. 建立負載平衡器

```bash
gcloud compute network-endpoint-groups create stock-market-heat-neg \
  --region=$REGION --network-endpoint-type=serverless --cloud-run-service=stock-market-heat
```

```bash
gcloud compute backend-services create stock-market-heat-backend \
  --global --load-balancing-scheme=EXTERNAL_MANAGED
```

```bash
gcloud compute backend-services add-backend stock-market-heat-backend --global \
  --network-endpoint-group=stock-market-heat-neg --network-endpoint-group-region=$REGION
```

```bash
gcloud compute url-maps create stock-market-heat-lb --default-service=stock-market-heat-backend
```

```bash
gcloud compute ssl-certificates create stock-market-heat-cert --domains=cara.tw --global
```

```bash
gcloud compute target-https-proxies create stock-market-heat-https \
  --url-map=stock-market-heat-lb --ssl-certificates=stock-market-heat-cert
```

```bash
gcloud compute forwarding-rules create stock-market-heat-https --global \
  --load-balancing-scheme=EXTERNAL_MANAGED --target-https-proxy=stock-market-heat-https \
  --address=stock-market-heat-ip --ports=443
```

#### 4. HTTP 轉到 HTTPS

```bash
cat > /tmp/stock-market-heat-redirect.yaml <<'YAML'
name: stock-market-heat-redirect
defaultUrlRedirect:
  httpsRedirect: true
  redirectResponseCode: MOVED_PERMANENTLY_DEFAULT
YAML
```

```bash
gcloud compute url-maps import stock-market-heat-redirect --global --source=/tmp/stock-market-heat-redirect.yaml
```

```bash
gcloud compute target-http-proxies create stock-market-heat-http --url-map=stock-market-heat-redirect
```

```bash
gcloud compute forwarding-rules create stock-market-heat-http --global \
  --load-balancing-scheme=EXTERNAL_MANAGED --target-http-proxy=stock-market-heat-http \
  --address=stock-market-heat-ip --ports=80
```

#### 5. 讓服務知道自己的網域

`PUBLIC_ORIGIN` 用在 AI 端點的 Origin 檢查，以及 `robots.txt`、`sitemap.xml` 的網址（SPEC §11.5）。

- 照「建立 GCP 資源」第 7 步建立的 trigger 已經是 `_PUBLIC_ORIGIN=https://cara.tw`，不用再改；如果當時暫時填了 `*.run.app` 網址，要改回 `https://cara.tw`。
- 想立刻生效，也可以直接更新服務：

```bash
gcloud run services update stock-market-heat --region=$REGION --update-env-vars=PUBLIC_ORIGIN=https://cara.tw
```

#### 6. 等憑證生效並檢查

DNS 生效後，代管憑證通常 15–60 分鐘會變成 `ACTIVE`：

```bash
gcloud compute ssl-certificates describe stock-market-heat-cert --global \
  --format='value(managed.status,managed.domainStatus)'
```

變成 `ACTIVE` 後確認：

```bash
curl -sI http://cara.tw | head -3
```

```bash
curl -s https://cara.tw/health
```

```bash
curl -s https://cara.tw/robots.txt
```

再用瀏覽器打開 `https://cara.tw`：首頁有資料、個股頁的 AI 解讀可以用（Origin 正確）、盤中的即時分頁會連上 WebSocket。

#### 7.（建議）關閉 `*.run.app` 直接存取

確認 `cara.tw` 正常後，只讓流量從負載平衡器進來，避免同一個網站有兩個網址被搜尋引擎收錄：

```bash
gcloud run services update stock-market-heat --region=$REGION --ingress=internal-and-cloud-load-balancing
```

Cloud Run Job（daily、backfill）不受影響。之後要改回來，把 `--ingress` 設成 `all`。

#### 之後要加 `www.cara.tw`

憑證要同時包含兩個網域（代管憑證建立後不能修改網域，要建一張新的再換上去），並在 url-map 加一條把 `www.cara.tw` 轉到 `cara.tw` 的規則；DNS 加一筆 `www` 的 A 記錄指到同一個 IP。
