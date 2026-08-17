# RECORDING DAY — Cold Start Checklist + Word-for-Word Script

## PART 0 — Before you hit record: fresh start from scratch

Run these in order, in your `app/` directory. This assumes the cluster was deleted
(as recommended before closing the laptop). If it's still running, skip to "Verify" below.

```bash
# 1. Create the cluster
k3d cluster create nimbus --agents 0
kubectl get nodes

# 2. Load your backend image (built earlier — rebuild if you changed code)
docker build -t nimbus-backend:latest .
k3d image import nimbus-backend:latest --cluster nimbus

# 3. Apply everything in order
kubectl apply -f ../k8s/namespace.yaml
kubectl apply -f ../k8s/configmap.yaml
kubectl apply -f ../k8s/secret.yaml
kubectl apply -f ../k8s/postgres.yaml
kubectl apply -f ../k8s/deployment.yaml
kubectl apply -f ../k8s/service.yaml

# 4. Watch until everything is 1/1 Running (postgres pulls from the internet — give it ~90s)
kubectl get pods -n nimbus -w
# Ctrl+C once all 3 pods show 1/1 Running
```

**Verify (do this before recording, off-camera, to make sure it's all healthy):**
```bash
kubectl get pods -n nimbus
kubectl port-forward -n nimbus svc/backend-service 8080:80
```
In a second terminal:
```bash
curl localhost:8080/
curl localhost:8080/health
curl localhost:8080/ready
curl localhost:8080/api/dbtime
```
All four should return JSON with no errors. **Only start recording once this is confirmed clean.**

Keep the port-forward terminal open and visible for the whole recording — you'll refer back to it.

---

## PART 1 — LIVE DEMO (3–4 min)

**[Screen: terminal, cluster already running from Part 0]**

> "This is a minimal production-style stack — a Flask backend and PostgreSQL, running on Kubernetes locally via k3d, deployed through Docker and automated with GitHub Actions."

**Show pods:**
```bash
kubectl get pods -n nimbus -o wide
```
> "Three pods: two backend replicas for redundancy, and one PostgreSQL instance. All showing 1/1 Ready."

**Show deployments and services:**
```bash
kubectl get deployments -n nimbus
kubectl get services -n nimbus
```
> "The backend Service exposes the app; the Postgres Service is internal-only, ClusterIP, not reachable from outside the cluster — only the backend pods can talk to it."

**Show the app working (port-forward already running in your other terminal):**
```bash
curl localhost:8080/
curl localhost:8080/health
curl localhost:8080/ready
curl localhost:8080/api/dbtime
```
> "`/` confirms the app is up. `/health` is the liveness check — just confirms the process itself is alive, doesn't touch the database. `/ready` is the readiness check — it does check the database, so Kubernetes only routes traffic here if the DB is actually reachable. And `/api/dbtime` proves real connectivity — it's querying Postgres directly and returning the server's current time."

**Show CI/CD:**
> "Now let me show the CI/CD side." [Switch to GitHub, show the Actions tab, a green run]
> "Every push to main triggers this workflow — checks out the code, installs dependencies as a sanity check, builds the Docker image, and pushes it to GitHub Container Registry, tagged both `latest` and with the commit SHA."
[Show the image in the Packages/GHCR tab]
> "One honest limitation I want to call out: this runner is on GitHub's cloud infrastructure — it has no network path to reach my local k3d cluster on my laptop. So the deploy step in this pipeline is written for a remote cluster with a kubeconfig secret, and is disabled by default. For local development, deployment is `kubectl apply` run manually, which is a completely normal and common pattern before teams move to GitOps."

---

## PART 2 — ARCHITECTURE (2–3 min)

**[Screen: can be a whiteboard/diagram, or just talk over the terminal]**

> "Here's the flow end to end:
> Developer pushes code to GitHub → GitHub Actions builds and pushes a Docker image to GitHub Container Registry → that image gets deployed into Kubernetes → Kubernetes runs two things: the backend deployment, and PostgreSQL.

> I chose k3d over full kind or Minikube specifically because it's lighter-weight — it runs k3s instead of upstream Kubernetes, which matters a lot on constrained hardware, and I hit exactly that constraint during setup, which I'll actually walk through in the debugging section since it's a great real-world example.

> For configuration, I split things into a ConfigMap for non-sensitive values like DB host and port, and a Secret for the database password — so the password is never hardcoded into the image or checked into git in plaintext.

> For reliability, I'm using Kubernetes readiness and liveness probes. The key idea: a process being *alive* doesn't mean it's *ready to serve traffic*. My `/health` endpoint never touches the database, so a database outage doesn't cause Kubernetes to kill and restart otherwise-healthy backend pods. But my `/ready` endpoint does check the database, so if Postgres is down, Kubernetes pulls that pod out of the Service's routing — no user traffic hits a pod that can't actually serve a real request.

> I also set explicit resource requests and limits on both containers, so the scheduler makes informed placement decisions and one runaway pod can't starve the node."

---

## PART 3 — FAILURE DEBUGGING (2–3 min)

**[Screen: terminal]**

> "Now I'm going to break this on purpose and walk through how I'd actually debug it."

**Trigger the failure:**
```bash
kubectl set env deployment/backend DB_HOST=wrong-postgres-service -n nimbus
```

> "I just pointed the backend at a database hostname that doesn't exist. Let's see what happens."

```bash
curl localhost:8080/api/dbtime
```
> "503 — the endpoint that needs the database is failing. First question: what's actually going on here?"

```bash
kubectl get pods -n nimbus
```
> "Pods are still Running, no restarts. That already tells me something — this isn't a crash, the process itself is fine. That rules out a code bug or a container-level failure and points toward a connectivity problem."

```bash
kubectl describe pod -n nimbus -l app=backend
```
> "Here — the readiness probe is failing. That's the mechanism actually removing this pod from serving traffic right now, even though the pod is technically Running."

```bash
kubectl logs -n nimbus -l app=backend --tail=20
```
> "And here's the smoking gun in the logs: a database connection error, specifically a hostname resolution failure for `wrong-postgres-service`."

```bash
kubectl exec -it <pod-name> -n nimbus -- sh -c "getent hosts wrong-postgres-service"
```
> "Confirms it directly from inside the pod — that hostname simply doesn't resolve. Let's confirm the actual Postgres Service is fine and this isn't a Postgres-side problem."

```bash
kubectl get svc -n nimbus
kubectl get pods -n nimbus -l app=postgres
```
> "Postgres Service exists, Postgres pod is healthy — so the database itself was never the problem. This is purely a misconfigured environment variable on the backend."

**Fix it:**
```bash
kubectl set env deployment/backend DB_HOST=postgres-service -n nimbus
kubectl rollout status deployment/backend -n nimbus
```

**Verify recovery:**
```bash
curl localhost:8080/ready
curl localhost:8080/api/dbtime
```
> "Both back to 200, and `/api/dbtime` is returning a real timestamp again — confirmed recovery."

---

## PART 4 — TRADEOFFS (1–2 min)

> "A few things I intentionally simplified for this 90-minute scope:
> - PostgreSQL uses `emptyDir` storage, which is not persistent — if that pod gets rescheduled, the data is gone. In production I'd use a PersistentVolumeClaim backed by real durable storage.
> - I used `POSTGRES_HOST_AUTH_METHOD=trust` to get local auth working quickly — that disables password verification entirely. Fine for a local demo, never acceptable in production; I'd configure proper `pg_hba.conf` rules with SCRAM authentication instead.
> - No ingress, no TLS, no external monitoring stack, no autoscaling.

> On scale: at 10 users, this setup is completely fine as-is. At 1,000 users, the single Postgres pod becomes both a single point of failure and a bottleneck — I'd move to a managed database or set up replication, and add a HorizontalPodAutoscaler on the backend. At 100,000 users, I'd need a managed Kubernetes service, connection pooling like pgbouncer in front of Postgres, a CDN and ingress with autoscaling, centralized logging with something like Loki or the ELK stack, real metrics via Prometheus and Grafana, and a GitOps-based deployment pipeline with ArgoCD or Flux instead of manual kubectl applies.

> In a real production environment I'd also add network policies to restrict pod-to-pod traffic, a proper secrets manager like Vault, and a documented backup and disaster recovery plan — none of which exist here, intentionally, given the scope."

---

## Quick reference — command cheat sheet to have visible during recording

```bash
kubectl get pods -n nimbus -o wide
kubectl get deployments -n nimbus
kubectl get services -n nimbus
kubectl describe pod <pod> -n nimbus
kubectl logs <pod> -n nimbus
kubectl logs <pod> -n nimbus --previous
kubectl get events -n nimbus --sort-by=.lastTimestamp
kubectl exec -it <pod> -n nimbus -- sh
kubectl rollout status deployment/backend -n nimbus
kubectl rollout undo deployment/backend -n nimbus
```

## Post-recording cleanup
```bash
k3d cluster delete nimbus
```
