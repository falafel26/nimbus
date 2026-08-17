# Nimbus — Minimal Production-Style Stack

A tiny Flask API + PostgreSQL, deployed on Kubernetes (Kind/Minikube), built via GitHub Actions CI/CD,
with probes-based reliability, basic observability, and a rehearsed failure/debug scenario.

## 0. Prerequisites

```bash
docker --version
kind version        # or: minikube version
kubectl version --client
git --version
```

## 1. Stand up the cluster

```bash
kind create cluster --name nimbus
kubectl cluster-info --context kind-nimbus
```
**Verify:** `kubectl get nodes` shows a Ready node.
**Common failure:** Docker not running → start Docker Desktop / dockerd first.

## 2. Build and load the image

```bash
cd app
docker build -t nimbus-backend:latest .
kind load docker-image nimbus-backend:latest --name nimbus
```
**Verify:** `docker images | grep nimbus-backend`
**Common failure:** `kind load` "image not found" → build must complete successfully first; check `docker build` exit code.

**What to say in the video:** "I'm using a slim Python base image, a non-root user, and gunicorn instead of Flask's dev server — this mirrors a real production container."

## 3. Apply Kubernetes manifests, in order

```bash
kubectl apply -f k8s/namespace.yaml
kubectl apply -f k8s/configmap.yaml
kubectl apply -f k8s/secret.yaml
kubectl apply -f k8s/postgres.yaml
kubectl apply -f k8s/deployment.yaml
kubectl apply -f k8s/service.yaml
```
**Verify:**
```bash
kubectl get pods -n nimbus -o wide
kubectl get svc -n nimbus
```
All pods should reach `Running` / `1/1 Ready`.

**Common failure:** backend pods `CrashLoopBackOff` before postgres is ready → the `/ready` probe will just report 503 until Postgres comes up; this is expected transient behavior, not a bug (liveness `/health` doesn't depend on DB, so it won't restart the pod for this reason).

**What to say in the video:** "Namespace isolates this app; ConfigMap holds non-secret config; Secret holds the DB password — never hardcoded in the image or YAML committed to git in a real repo."

## 4. End-to-end test

```bash
kubectl port-forward -n nimbus svc/backend-service 8080:80
curl localhost:8080/
curl localhost:8080/health
curl localhost:8080/ready
curl localhost:8080/api/dbtime
```
**Verify:** `/api/dbtime` returns a JSON timestamp from Postgres.

## 5. CI/CD

Push this repo to GitHub. The `ci-cd.yml` workflow builds and pushes the image to GHCR automatically on every push to `main`.

**Important limitation (be upfront about this in the video):** a GitHub-hosted runner cannot reach a Kind/Minikube cluster on your laptop — there's no network path in. So the `deploy` job is disabled by default and documented as designed for a *remote* cluster with a kubeconfig stored in GitHub Secrets. For this local demo, the realistic pattern is: CI builds+pushes the image automatically; deployment to the local cluster is `kubectl apply` / `kubectl set image` run manually, which is exactly what a lot of real local-dev workflows look like before GitOps takes over.

**Verify:** check the Actions tab — the build-and-push job goes green, and the image appears in your GitHub Packages/GHCR tab.

## 6. Reliability demonstration (probes)

```bash
kubectl get pods -n nimbus
kubectl describe pod <backend-pod> -n nimbus | grep -A5 Readiness
```
Show that a pod failing `/ready` gets pulled out of the Service's Endpoints (traffic isn't sent to it), while `/health` failures are what trigger a restart. Explain the tradeoff: too-aggressive probes cause flapping restarts of healthy-but-slow pods; too-lax probes leave dead pods serving traffic.

## 7. Observability

```bash
kubectl get pods -n nimbus
kubectl get deployments -n nimbus
kubectl get services -n nimbus
kubectl describe pod <pod> -n nimbus
kubectl logs <pod> -n nimbus
kubectl get events -n nimbus --sort-by=.lastTimestamp
kubectl top pods -n nimbus   # if metrics-server is installed
```

## 8. Intentional failure simulation

```bash
kubectl set env deployment/backend DB_HOST=wrong-postgres-service -n nimbus
```

### Debugging methodology (say this out loud in the video)
1. **What's failing?** `curl` to `/api/dbtime` starts returning 503.
2. **Is the pod running?** `kubectl get pods -n nimbus` — yes, still Running (liveness doesn't depend on DB).
3. **Is it restarting?** No restarts — this rules out a crash; points to a connectivity issue, not a code bug.
4. **Are probes failing?** `kubectl describe pod <pod>` shows `/ready` failing → pod removed from Service endpoints.
5. **What do logs say?** `kubectl logs <pod> -n nimbus` shows `could not translate host name "wrong-postgres-service"`.
6. **Is the Service correct?** `kubectl get svc -n nimbus` — `postgres-service` exists and is fine; the *app's env var* is what's wrong, not the Service.
7. **Can the app resolve the DB hostname?** `kubectl exec -it <pod> -n nimbus -- sh -c "getent hosts wrong-postgres-service"` fails — confirms DNS resolution failure for that name.
8. **Are env vars correct?** `kubectl exec -it <pod> -n nimbus -- env | grep DB_HOST` shows the bad value.
9. **Is Postgres actually running?** `kubectl get pods -n nimbus -l app=postgres` — yes, healthy; rules out DB itself being the problem.
10. **Root cause:** `DB_HOST` was pointed at a nonexistent service name.
11. **Fix:**
```bash
kubectl set env deployment/backend DB_HOST=postgres-service -n nimbus
kubectl rollout status deployment/backend -n nimbus
curl localhost:8080/api/dbtime
```
12. **Verify recovery:** `/ready` returns 200, `/api/dbtime` returns a timestamp again.

## 9. Debugging command toolkit

| Command | Hypothesis it tests |
|---|---|
| `kubectl get pods -o wide` | Is the pod scheduled and running at all? |
| `kubectl get endpoints` | Is the Service actually routing to healthy pods? |
| `kubectl describe pod <pod>` | What do probe failures / events on this pod say? |
| `kubectl logs <pod>` | What is the application itself reporting? |
| `kubectl logs <pod> --previous` | Did the *last* crashed instance log something different? |
| `kubectl get events --sort-by=.lastTimestamp` | What has the cluster observed recently, in order? |
| `kubectl exec -it <pod> -- sh` | Can I check DNS/env/connectivity from inside the pod directly? |
| `kubectl rollout status/history/undo` | Can I confirm or roll back a bad deployment? |

## 10. Cleanup

```bash
kind delete cluster --name nimbus
```

---

## Video script (8–12 min)

**Part 1 — Live demo (3–4 min):** Show `kubectl get pods/svc/deploy`, `curl` the endpoints, show the Actions tab going green, show the image in GHCR.

**Part 2 — Architecture (2–3 min):**
```
Developer → GitHub → GitHub Actions → Docker Build → GHCR → Kubernetes (Backend + PostgreSQL)
```
Explain: Kind for a fast local cluster; Flask+Postgres kept intentionally small so infra is the focus; ConfigMap/Secret separation; probes as the reliability layer.

**Part 3 — Failure debugging (2–3 min):** Walk the 12-step methodology above live, showing each command's output before stating the conclusion.

**Part 4 — Tradeoffs (1–2 min):**
- *Simplified:* single-replica Postgres with `emptyDir` (non-persistent), no ingress/TLS, no external monitoring stack, secrets applied manually rather than via a vault.
- *Breaks at 10 users:* probably fine as-is.
- *Breaks at 1,000 users:* single Postgres pod becomes a bottleneck/SPOF; need a managed DB or replication; backend needs HPA.
- *Breaks at 100,000 users:* need managed Kubernetes, connection pooling (pgbouncer), CDN/ingress with autoscaling, centralized logging (e.g. Loki/ELK), external metrics (Prometheus/Grafana), multi-AZ DB, GitOps-based multi-environment promotion.
- *Production additions:* managed K8s (EKS/GKE/AKS), managed Postgres (RDS/Cloud SQL), a secret manager (Vault/Sealed Secrets), Prometheus+Grafana, centralized logs, ingress+TLS, HPA, PersistentVolumes with real storage classes, GitOps (ArgoCD/Flux), network policies, backup/DR plan.

## Pre-submission checklist

- [ ] Cluster running, all pods Ready
- [ ] `/`, `/health`, `/ready`, `/api/dbtime` all verified working
- [ ] CI workflow ran successfully at least once (green in Actions tab)
- [ ] Image visible in GHCR
- [ ] Probes demonstrated (describe pod output shown)
- [ ] Failure genuinely triggered live, not faked
- [ ] Recovery verified after fix
- [ ] Video covers all 4 parts within 8–12 minutes
