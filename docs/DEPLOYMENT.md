# Deploy ShieldPay on Render

## Hosting choice

The frontend and Python API run together as one Docker web service. SQLite
requires a writable filesystem and one application worker. GitHub Pages alone
cannot host this application.

The included [Render Blueprint](../render.yaml) uses the **free** compute plan:

- HTTPS URL supplied by Render.
- Sleeps after 15 minutes without inbound traffic; waking takes about a minute.
- Local SQLite data is lost on sleep, restart, or redeploy.
- Starts with 20 seeded rules; run simulations again to populate the dashboard.
- No paid disk or paid compute is provisioned by this configuration.

Source: [Render free-service limitations](https://render.com/docs/free).

For a persistent, always-on version, select a paid web-service compute plan and
attach a persistent disk at `/data`. Keep `FRAUD_DB_PATH=/data/fraud.db`, one
instance, and one Uvicorn worker. Upgrading the workspace subscription alone
does not upgrade the service. Check current Render pricing before purchasing.
A VPS can also run the supplied Docker Compose stack with persistent storage,
but needs HTTPS ingress, server maintenance, and backups.

An external database could preserve free-tier data, but this application
currently uses SQLite-specific SQL; adding a Postgres URL is not sufficient.
Free compute sleep would still apply.

## Deployment steps

Repository publication is deferred until the project walkthrough is complete.
The standard Blueprint route below needs the project pushed to GitHub first.

1. Push the reviewed source to your chosen GitHub repository.
2. In Render, choose **New → Blueprint** and connect that repository.
3. Select the branch containing `render.yaml`, review the free service, and deploy.
4. Render builds the existing Dockerfile and starts Uvicorn on port 8000.
   The Blueprint explicitly sets `PORT=8000` to match it.
5. In the service's **Environment** section, retrieve the generated
   `FRAUD_API_KEY`. Keep it out of source control.
6. Open the HTTPS URL shown by Render, then **API connection** in the console.
   Enter the key and choose **Save and connect**.
7. The key lives only in the browser tab's memory. Re-enter it after reloading.
   Anyone given this shared key can submit transactions, change rules, and
   resolve cases; there are no individual accounts or roles.

For manual creation instead of a Blueprint, choose **New → Web Service**,
connect the repository, select **Docker** and **Free**, set health check
`/healthz`, and configure:

| Variable | Value |
| --- | --- |
| `PORT` | `8000` |
| `FRAUD_DB_PATH` | `/data/fraud.db` |
| `FRAUD_API_KEY` | A newly generated secret |

The Blueprint generates the key automatically; manual service creation does not.
Use the Dockerfile's default command; no separate frontend build is required.

## Verify the live link

1. Visit `/healthz`: expect `status: ok`.
2. Visit `/`: the analyst console should load.
3. Before entering the key, domain data requests should return HTTP 401.
4. Enter the key and run **Normal spending**: total increases by 3.
5. Run **High-value payment**, inspect a decline, and resolve its case with notes.
6. Visit **Audit trail → Verify integrity**: expect a valid chain.
7. Open `/docs`, click **Authorize**, and use the same API key for API testing.
8. On the free tier, expect a fresh database after sleep/restart. On a paid
   persistent-disk service, restart and confirm your records remain.

`/healthz`, `/metrics`, the frontend, and API documentation are public; the shared
key protects `/api/v1/*`. Metrics expose aggregate counts and latency.

## Troubleshooting

- **Loading page after inactivity:** expected free-tier cold start. Open the
  link about a minute before a presentation.
- **401 in the console:** enter the service's API key again.
- **Empty dashboard after waking:** ephemeral SQLite was reset; rerun scenarios.
- **Build fails:** inspect Render's build logs, particularly dependency installation.
- **Health check fails:** inspect runtime logs; verify port 8000 and the writable
  `/data` directory.
- **Service suspended:** check Render's usage/billing page; free hours and bandwidth
  limits can suspend a service.

Deployment configuration being present does not mean the service is deployed.
A live URL can only be verified after Render has built and started the service.
