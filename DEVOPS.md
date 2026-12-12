# DevOps documentation

This document describes how ShortlistAI is built, scanned, delivered and run on AWS, why the main decisions were made, and where the gaps are. The [README](README.md) gives the short version.

Everything here describes what was actually built. Items that are not built yet are listed under [Known limitations](#known-limitations) and [Roadmap](#roadmap), not presented as features.

## Contents

1. [Architecture](#architecture)
2. [Infrastructure](#infrastructure)
3. [CI/CD pipeline](#cicd-pipeline)
4. [Deployment and rollback](#deployment-and-rollback)
5. [Security decisions](#security-decisions)
6. [Trade-offs](#trade-offs)
7. [Known limitations](#known-limitations)
8. [Roadmap](#roadmap)
9. [Setup as built](#setup-as-built)
10. [Operating notes](#operating-notes)
11. [Evidence](#evidence)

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

The application is stateless and runs as a single container with a single uvicorn worker, because WebSocket state is kept in memory. Nginx is the only published entry point.

## Infrastructure

Everything runs in an AWS Learner Lab account in `us-east-1` (about $50 of credit, sessions of roughly three hours). Resources were created by hand in the AWS console; there is no infrastructure-as-code.

| Component | Details |
|---|---|
| Jenkins server | EC2 `t3.medium`, Ubuntu 24.04, 2 GiB swap, Java 21, Jenkins LTS 2.580.3, `docker.io` |
| App server | EC2 `t3.medium`, Ubuntu 24.04, Docker, Compose stack in `/opt/shortlistai` (application + `nginx:1.27-alpine`) |
| Registry | GitHub Container Registry, `ghcr.io/rayenouerghui/shortlistai` (public package) |
| SSH key pair | `shortlistai-key`, login as user `ubuntu` |
| Instance metadata | IMDSv2 required, hop limit 1, no IAM role attached |

### Security groups

| Group | Inbound rules | Outbound |
|---|---|---|
| `jenkins-sg` | SSH (22) and TCP 8080 from one admin address (`/32`) | All |
| `app-sg` | SSH (22) from `jenkins-sg`; SSH (22) from the admin address; HTTP (80) from the admin address | All |

Only the admin address can reach the application in a browser. Jenkins reaches the app server over SSH through the security-group rule, using the private network.

## CI/CD pipeline

Jenkins is the primary CI/CD system. The job `shortlistai` is a Pipeline from SCM that tracks the branch `devops/containerize` and polls the repository every two minutes (`H/2`). The pipeline is defined in the `Jenkinsfile`.

| # | Stage | Purpose |
|---|---|---|
| 1 | Checkout info | Records the commit; the image tag is the 7-character commit SHA |
| 2 | Test | Runs the automated tests |
| 3 | Validate Compose | `docker compose config` catches errors in `docker-compose.yml` before anything is built |
| 4 | Build image | Builds the application image |
| 5 | Trivy report | Produces a vulnerability report for the image (informational) |
| 6 | Trivy gate | Fails the build on fixable CRITICAL vulnerabilities (`aquasec/trivy:0.69.3`) |
| 7 | Push image | Pushes the image to GHCR with the `ghcr-creds` credential |
| 8 | Deploy | Runs `scripts/deploy.sh` on the app server over SSH with the `app-deploy-key` credential |

Because images are tagged with the commit SHA, every running version can be traced back to exactly one commit.

A GitHub Actions workflow (`.github/workflows/ci.yml`) runs on `main` and `devops/**` as a secondary check.

## Deployment and rollback

`scripts/deploy.sh` runs on the app server and only calls a deploy successful when the application is healthy.

```mermaid
sequenceDiagram
    participant J as Jenkins
    participant S as App server (deploy.sh)
    participant H as Nginx and /api/health
    J->>S: SSH, run deploy.sh with the new tag
    S->>S: record current tag in .current_tag
    S->>S: docker compose up with the new tag
    loop poll until healthy or timeout, about 2 minutes
        S->>H: GET /api/health
    end
    alt healthy
        S-->>J: DEPLOY OK, exit 0
    else never healthy
        S->>S: ROLLING BACK to the previous tag
        S-->>J: exit 1, build ends red
    end
```

1. The currently running tag is saved to `/opt/shortlistai/.current_tag`.
2. The new tag is deployed with Docker Compose.
3. `/api/health` is polled through Nginx for about two minutes.
4. If the application never becomes healthy, the previous tag is restored and the script exits with an error, so Jenkins marks the build as failed.

### Rollback test (verified)

To prove the mechanism works, the health endpoint was deliberately broken (commit `4e13e60`) and pushed through the pipeline:

- the health check returned `503`;
- the log showed `DEPLOY FAILED`, then `ROLLING BACK to 740ca8b`, then `ROLLBACK OK`;
- the build finished red, as designed (build #6);
- the change was reverted in `9a6d28e`, and the revert built and deployed green (build #7).

## Security decisions

| Concern | Decision | Residual risk |
|---|---|---|
| The user's LLM key travels in a request header | The server holds no LLM key: the `NVIDIA_API_KEY` fallback is deliberately not set; each user supplies their own | Without HTTPS the key is sent unencrypted (see limitations) |
| SSRF through the user-supplied `X-AI-Base-URL` header | IMDSv2 required, hop limit 1, no IAM role, Nginx basic auth in front | The application still accepts the header; the impact is reduced, not removed |
| Exposure | Only port 80 is published; the application container is reachable only through Nginx | Plain HTTP |
| Network access | Security groups allow Jenkins and the application only from one admin address | The address must be updated when the home IP changes |
| Deploy access | Dedicated deploy key, dedicated `deploy` user, key-only SSH, password authentication disabled on the app server | `docker` group membership is root-equivalent |
| Supply chain | Pinned Python requirements; pinned image and scanner versions; Trivy gate before the push | HIGH findings are not triaged yet |
| Pipeline secrets | Registry and SSH credentials are stored in the Jenkins credential store | The registry token is a short-lived personal access token |
| Privacy | CV content was removed from application logs | None known |

## Trade-offs

- **Polling instead of webhooks.** The Jenkins UI is reachable only from one admin address, so GitHub cannot call a webhook. Polling every two minutes is the cost of keeping Jenkins closed.
- **In-place deploy.** The container is recreated on the same host, so there is a short interruption. Zero-downtime strategies (blue/green, rolling) would need more than one app instance, which was out of scope for a $50 lab budget.
- **Single worker.** In-memory WebSocket state rules out multiple workers or replicas without changing the application.
- **Public image.** The package is public so the app server pulls without registry credentials. This is acceptable only because the application is open source; the image must never contain secrets.
- **Trivy gate on fixable CRITICAL only.** It avoids blocking on issues that have no upstream fix. It also means HIGH findings do not stop a release until they are triaged.
- **Manual infrastructure.** Console clicks are fast for a short-lived lab but are not reproducible by code; the setup is documented below instead.
- **Two long-lived keys.** Two private keys were displayed in plain text during setup. Because the lab is temporary they will be destroyed at teardown; in a real environment they would be rotated immediately.

## Known limitations

- **No HTTPS.** Do not use real LLM keys or real CVs until this is fixed.
- **No monitoring or alerting.**
- **Trivy HIGH findings have not been triaged**, and the gate has only been seen passing; its failure path has not been exercised.
- **Jenkins UI over plain HTTP**, restricted to a single IP.
- **`docker` group is root-equivalent** for the `deploy` user.
- **Polling, not webhooks.**
- **Not zero-downtime.**
- **Registry token expires after 7 days** and must be rotated; a failed Push image stage with `unauthorized` is the symptom.
- **Temporary lab.** Instances stop at the end of each session and public IPs change on restart.

## Roadmap

1. HTTPS with a free DuckDNS hostname and Let's Encrypt (decide between opening ports 80 and 443 or DNS validation), keeping basic auth.
2. Monitoring in Compose: Prometheus, Grafana, Node Exporter, cAdvisor (check memory headroom first).
3. Triage the Trivy HIGH findings and exercise the gate's failure path.
4. Replace polling with a webhook, or move to a setup where Jenkins can receive one safely.
5. Short screen recording of the full flow: push, production, rollback.
6. Teardown: terminate both instances, delete volumes, security groups and key pairs, rotate or delete the GitHub token and the Jenkins credentials, and confirm in billing that no resources remain.

## Setup as built

This is a record of what was configured, in order. It is not a scripted installer.

1. **AWS account.** Learner Lab, region `us-east-1`. Create the key pair `shortlistai-key` and keep the `.pem` file outside the repository.
2. **Security groups.** Create `jenkins-sg` and `app-sg` with the rules in [Security groups](#security-groups).
3. **Instances.** Launch two `t3.medium` Ubuntu 24.04 instances: one with `jenkins-sg`, one with `app-sg`. Require IMDSv2, set the metadata hop limit to 1 and attach no IAM role.
4. **Jenkins server.** Add 2 GiB of swap, install Java 21, Jenkins LTS and `docker.io`. Install the suggested plugins and create an administrator account.
5. **App server.** Install Docker. Create the `deploy` user with key-only SSH access and Docker permissions. Disable SSH password authentication.
6. **Application stack.** Place `docker-compose.yml` and `nginx/nginx.conf` in `/opt/shortlistai`. Nginx publishes port 80 only and requires basic auth (user `admin`; the password lives in a password manager, never in this repository).
7. **Deploy key.** Generate a dedicated key pair for deployments. The private key stays on the Jenkins server in `/var/lib/jenkins/.ssh/`; the public key goes into the `deploy` user's authorized keys.
8. **Registry.** Make the GHCR package public. Create a classic personal access token with the `write:packages` scope and a 7-day expiry.
9. **Jenkins credentials.** Add `ghcr-creds` (username and token) and `app-deploy-key` (SSH username with private key, user `deploy`).
10. **Jenkins job.** Create a Pipeline job named `shortlistai` from SCM, repository `https://github.com/rayenouerghui/ShortlistAI.git`, branch `*/devops/containerize`, with Poll SCM set to `H/2`.
11. **First run.** Push a commit and watch the stages; the first fully green run deployed commit `740ca8b`.

## Operating notes

Learner Lab sessions end by stopping the instances. Disks are kept, but after every restart:

- public IPs change and the admin address may change; check it with `curl -s https://checkip.amazonaws.com` and update the security-group rules;
- private IPs stay the same, so Jenkins still reaches the app server;
- never press **Reset** on the lab, it deletes the resources.

## Evidence

| Screenshot | What it shows |
|---|---|
| [`docs/screenshots/jenkins-pipeline-overview.png`](docs/screenshots/jenkins-pipeline-overview.png) | Pipeline Overview of a successful run, all stages green |
| [`docs/screenshots/rollback-log.png`](docs/screenshots/rollback-log.png) | Failed health check, rollback to `740ca8b`, build red as designed |
| [`docs/screenshots/aws-sg-jenkins.png`](docs/screenshots/aws-sg-jenkins.png) | `jenkins-sg` as created: SSH and 8080 from a single address |
| [`docs/screenshots/aws-sg-app.png`](docs/screenshots/aws-sg-app.png) | `app-sg` inbound rules |
| [`docs/screenshots/app-running.png`](docs/screenshots/app-running.png) | The application served through Nginx |
