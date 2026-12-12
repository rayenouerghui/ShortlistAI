# ShortlistAI: Containerised CI/CD on AWS

<p align="center">
  <img src="https://cdn.jsdelivr.net/npm/devicon@2.18.0/icons/amazonwebservices/amazonwebservices-plain.svg" alt="AWS" title="AWS" width="56" height="56">
&nbsp;&nbsp;
  <img src="https://cdn.jsdelivr.net/npm/devicon@2.18.0/icons/jenkins/jenkins-original.svg" alt="Jenkins" title="Jenkins" width="56" height="56">
&nbsp;&nbsp;
  <img src="https://cdn.jsdelivr.net/npm/devicon@2.18.0/icons/docker/docker-original.svg" alt="Docker" title="Docker" width="56" height="56">
&nbsp;&nbsp;
  <img src="https://cdn.jsdelivr.net/npm/devicon@2.18.0/icons/nginx/nginx-original.svg" alt="Nginx" title="Nginx" width="56" height="56">
&nbsp;&nbsp;
  <img src="https://cdn.jsdelivr.net/npm/devicon@2.18.0/icons/fastapi/fastapi-original.svg" alt="FastAPI" title="FastAPI" width="56" height="56">
&nbsp;&nbsp;
  <img src="https://cdn.jsdelivr.net/npm/devicon@2.18.0/icons/react/react-original.svg" alt="React" title="React" width="56" height="56">
</p>

![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)

ShortlistAI is an AI-assisted resume screening web application (FastAPI backend, React/Vite frontend). This repository is a **DevOps portfolio project**: the focus is not the application features but the delivery system around them: containerisation, an automated Jenkins CI/CD pipeline, vulnerability scanning, health-checked deployment and automatic rollback on AWS.

> **Status: lab environment, not ready for real use.** The deployment is currently served over plain HTTP. HTTPS is the next roadmap item and is required before any real API key or CV data is used. See [Known limitations](#known-limitations).

![ShortlistAI running behind the Nginx reverse proxy](docs/screenshots/app-running.png)
*The application served through the Nginx reverse proxy on the app server (after basic-auth login).*

## What is built

| Capability | Status |
|---|---|
| Hardened Docker image, Compose stack (app + Nginx reverse proxy) | Built and verified |
| Jenkins pipeline: test, build, scan, push, deploy | Built and verified (full green run, commit `c9f3a82`) |
| Health-checked deploy with automatic rollback | Built and verified (failure injected deliberately) |
| Trivy vulnerability gate (fails on fixable CRITICAL findings) | Built; only the passing path has been observed |
| HTTPS (Let's Encrypt) | Planned |
| Monitoring (Prometheus, Grafana, Node Exporter, cAdvisor) | Planned |

## Architecture

```mermaid
flowchart LR
    Dev["Developer"] -->|git push| GH["GitHub repository"]
    GH -->|SCM polling every 2 min| J["Jenkins server"]
    J -->|push image tagged with commit SHA| GHCR[("GHCR registry")]
    J -->|SSH, runs scripts/deploy.sh| APP
    GHCR -->|pull image| APP
    subgraph APP["App server (Docker Compose)"]
        N["Nginx :80 with basic auth"] --> A["FastAPI + React app, 1 uvicorn worker"]
    end
    U["User browser"] -->|HTTP :80| N
```

- **Jenkins server**: AWS EC2 `t3.medium`, Ubuntu 24.04, Jenkins LTS 2.580.3, Java 21, Docker.
- **App server**: AWS EC2 `t3.medium`, Ubuntu 24.04, Docker Compose stack in `/opt/shortlistai`. Only port 80 is published.
- **Registry**: `ghcr.io/rayenouerghui/shortlistai`, images tagged with the 7-character commit SHA.
- **Environment**: AWS Learner Lab, `us-east-1`. Infrastructure was created manually in the AWS console (no infrastructure-as-code).

## CI/CD pipeline

The pipeline is defined in the [`Jenkinsfile`](Jenkinsfile) and runs on every new commit to `devops/containerize` (Jenkins polls the repository every two minutes).

| # | Stage | What it does |
|---|---|---|
| 1 | Checkout info | Records the commit and derives the image tag (7-character SHA) |
| 2 | Test | Runs the automated tests |
| 3 | Validate Compose | Validates `docker-compose.yml` with `docker compose config` |
| 4 | Build image | Builds the application image |
| 5 | Trivy report | Produces a vulnerability report for the image |
| 6 | Trivy gate | Fails the build on fixable CRITICAL vulnerabilities (`aquasec/trivy:0.69.3`) |
| 7 | Push image | Pushes the image to GHCR using the `ghcr-creds` Jenkins credential |
| 8 | Deploy | Connects to the app server over SSH (`app-deploy-key` credential) and runs `scripts/deploy.sh` |

A GitHub Actions workflow (`ci.yml`) runs on `main` and `devops/**` as a secondary check. Jenkins is the primary CI/CD system.

![Jenkins Pipeline Overview: all stages of a successful run are green](docs/screenshots/jenkins-pipeline-overview.png)
*Jenkins Pipeline Overview of a successful run: all stages green.*

## Deployment and automatic rollback

> Commit hashes here are from after a history cleanup. The GHCR image tags and the screenshots keep the earlier ones: `740ca8b` is now `c9f3a82`, `9a6d28e` is now `52c369b`.

[`scripts/deploy.sh`](scripts/deploy.sh) runs on the app server and treats a deploy as successful only when the application is healthy:

1. Records the currently running image tag in `/opt/shortlistai/.current_tag`.
2. Deploys the new tag with Docker Compose.
3. Polls `/api/health` through Nginx for about two minutes.
4. If the application never becomes healthy, it restores the previous tag and exits with an error, so the Jenkins build ends red.

### Rollback test

To prove the rollback works, I deliberately broke the health endpoint (commit `a12dce7`) and pushed it through the pipeline. The health check returned `503`, the deploy was declared failed, the previous version `c9f3a82` was restored and the build finished red by design. The change was then reverted in `52c369b`, and that revert built and deployed green (build #7).

![Jenkins console showing the failed health check, the rollback to c9f3a82 and the red build](docs/screenshots/rollback-log.png)
*Jenkins console output: repeated 503 responses, `ROLLING BACK to c9f3a82`, `ROLLBACK OK`, build marked FAILURE as designed.*

## Security decisions

| Concern | Decision |
|---|---|
| LLM key handling | The server holds no LLM key: the `NVIDIA_API_KEY` fallback is deliberately not set, and each user supplies their own key. |
| SSRF through the user-supplied `X-AI-Base-URL` header | Impact reduced, not eliminated: instances require IMDSv2 with hop limit 1 and have no IAM role, so the metadata service has no credentials to hand out. Nginx basic auth keeps anonymous users out. |
| Exposure | Only port 80 is published; the application container is reachable only through Nginx. |
| Network access | Security groups limit Jenkins (SSH, port 8080) and the app's HTTP port to a single admin IP. App SSH is allowed only from the Jenkins security group and the admin IP. |
| Deploy access | Dedicated deploy key and dedicated `deploy` user on the app server; key-only SSH, password authentication disabled. |
| Supply chain | Pinned Python requirements and pinned image and scanner versions (`nginx:1.27-alpine`, Trivy 0.69.3); Trivy gate in the pipeline. |
| Pipeline secrets | Registry and SSH credentials live in the Jenkins credential store. |
| Privacy | CV content was removed from application logs. |

## Network access control

![jenkins-sg inbound rules: SSH 22 and TCP 8080 allowed only from a single /32 admin address](docs/screenshots/aws-sg-jenkins.png)
*`jenkins-sg` as created: SSH and the Jenkins UI (port 8080) are reachable only from a single admin address (redacted). Outbound traffic is unrestricted.*

![app-sg inbound rules: SSH from the Jenkins security group and the admin address, HTTP 80 from the admin address only](docs/screenshots/aws-sg-app.png)
*`app-sg` inbound rules: SSH only from the Jenkins security group and the admin address, HTTP (port 80) only from the admin address (addresses redacted).*

## Design notes

- **One container, one uvicorn worker.** WebSocket state is kept in memory, so the app must not run multiple workers.
- **Stateless application.** No database; a restart or rollback loses no persistent data.
- **Health endpoint.** `/api/health` was added to the application so the deploy script has something reliable to check.

## Repository layout

```
.
├── Jenkinsfile                 # CI/CD pipeline definition
├── Dockerfile                  # Hardened application image
├── docker-compose.yml          # App + Nginx stack
├── nginx/nginx.conf            # Reverse proxy and basic auth
├── scripts/deploy.sh           # Deploy, health check, rollback (runs on the app server)
├── .github/workflows/ci.yml    # Secondary CI check on GitHub Actions
├── DEVOPS.md                   # Detailed DevOps documentation
├── docs/APPLICATION.md         # Original application documentation
├── docs/screenshots/           # Evidence referenced in this README
└── ...                         # Application source (FastAPI backend, React frontend)
```

## Known limitations

These are documented deliberately; the project is meant to be honest about what it does not do yet.

- **No HTTPS.** Traffic, including the user's LLM key (sent in a request header), is unencrypted. Do not use real keys or real CVs until this is fixed.
- **No monitoring or alerting.**
- **Trivy HIGH findings have not been triaged.** The gate blocks only fixable CRITICAL findings, and its failure path has not been exercised yet.
- **Jenkins UI is served over HTTP**, restricted to a single IP.
- **The `deploy` user is in the `docker` group**, which is root-equivalent on the app server.
- **SCM polling instead of webhooks.**
- **In-place deploy.** The container is recreated, so there is a brief interruption; this is not a zero-downtime strategy.
- **Single instance, single worker.** No high availability.
- **Short-lived registry token.** The `ghcr-creds` credential is a classic personal access token with a 7-day expiry and must be rotated.
- **Temporary lab.** AWS Learner Lab instances stop at the end of each session and public IPs change on restart.

## Roadmap

1. HTTPS with a free DuckDNS hostname and Let's Encrypt, keeping basic auth.
2. Monitoring stack in Compose: Prometheus, Grafana, Node Exporter, cAdvisor.
3. Triage Trivy HIGH findings and exercise the gate's failure path.
4. Replace polling with a GitHub webhook.
5. Short screen recording of the full flow: push, production, rollback.

## Reproducing the setup

Infrastructure, Jenkins configuration, credentials and the step-by-step build are documented in [DEVOPS.md](DEVOPS.md). Documentation for the application itself is in [docs/APPLICATION.md](docs/APPLICATION.md).

## Credits and licence

ShortlistAI is a renamed and containerised fork of the open-source **ResuMate ATS** by **StanLeyM07 (Mualusi Mutele)**, released under the MIT licence. All credit for the original application goes to the original author. The DevOps work in this repository (containerisation, pipeline, deployment scripts, hardening and documentation) is by Rayen Ouerghui ([@rayenouerghui](https://github.com/rayenouerghui)).

Licensed under the [MIT License](LICENSE).
