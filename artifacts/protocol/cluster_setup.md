# Cluster setup

Instructions to reproduce the evaluation environment used in the article.

## Host machine

The results in the article were produced on:

| Component | Value |
| --- | --- |
| CPU | Intel Core i5-12400F (6 cores / 12 threads) |
| Memory | 48 GB DDR5 |
| OS | Ubuntu 22.04 LTS |
| Docker | 25.x |
| minikube | v1.33.0 |
| kubectl | v1.30.x |
| Python | 3.11 |

Minor differences in hardware (e.g. slower CPU, less memory) will change
absolute latencies but not the qualitative comparison between approaches.
A machine with **at least 8 GB free RAM** and **4 vCPUs** is required to
host the three parallel namespaces (MAS, baseline, platform-only).

## 1. Start minikube

```bash
minikube start \
    --cpus=4 \
    --memory=8192 \
    --kubernetes-version=v1.30.0 \
    --driver=docker

minikube addons enable metrics-server
```

## 2. Install kube-prometheus-stack

The observer agent depends on Prometheus (`prometheus-k8s.monitoring`) and
Alertmanager (`alertmanager-operated.monitoring`). The simplest way to get
both is the community Helm chart.

```bash
helm repo add prometheus-community \
    https://prometheus-community.github.io/helm-charts
helm repo update

helm install kube-prometheus-stack \
    prometheus-community/kube-prometheus-stack \
    --namespace monitoring --create-namespace \
    --set prometheus.prometheusSpec.scrapeInterval=15s \
    --set prometheus.prometheusSpec.evaluationInterval=15s
```

Wait until all pods in `monitoring` are `Running`:

```bash
kubectl -n monitoring get pods --watch
```

## 3. Apply the Incident CRD

```bash
kubectl apply -f deploy/crds/incident-crd.yaml
kubectl get crd incidents.incident.system
```

## 3.5. Build the agent image INSIDE minikube

All controller deployments reference `image: k8s-incident-mas:latest` with
`imagePullPolicy: IfNotPresent`. The image is **not** published to any
registry — it has to be built inside minikube's docker daemon so that
kubelet can pull it locally.

```bash
eval "$(minikube docker-env)"
docker build -t k8s-incident-mas:latest .
```

Skipping this step is the #1 cause of `ImagePullBackOff` on every agent pod.

You also need to rebuild the image **any time you change code** under
`services/`, `common/`, `plugins/`, `recovery_plugins/` or `collectors/`.

## 4. Deploy the MAS stack

```bash
kubectl apply -k deploy/
kubectl -n incident-system get deploy
```

Expected deployments:

* `observer-agent`
* `diagnostic-agent`
* `action-agent`
* `executor-agent`
* `recovery-agent`

## 5. Deploy the baseline stack

The baseline controller lives in its own namespace (`incident-system-baseline`)
so MAS and baseline can run side by side without interfering.

```bash
kubectl apply -k deploy-baseline/
kubectl -n incident-system-baseline get deploy
```

Expected:

* `observer-agent`
* `baseline-controller`
* `executor-agent`
* `recovery-agent`

## 6. Create workload namespaces

Each approach uses a dedicated namespace for the faulty workloads:

| Approach | Workload namespace |
| --- | --- |
| mas | `incident-demo-mas` |
| baseline | `incident-demo-baseline` |
| platform | `incident-demo` |

```bash
kubectl apply -f manifests/namespace-mas.yaml
kubectl apply -f manifests/namespace-baseline.yaml
kubectl apply -f manifests/namespace.yaml
```

## 7. Install Python dependencies

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

## 8. Sanity check

```bash
kubectl apply -f manifests/oom-app-mas.yaml
kubectl apply -f deploy/examples/oom-incident.yaml
kubectl get incidents -n incident-system
```

If everything is wired correctly, the incident should progress through the
multi-agent pipeline and eventually reach a terminal phase.
