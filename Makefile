.PHONY: test up deploy monitor test-load down
MONITORING_CHART_VERSION := 94.4.0

test:
	cd app && pytest -v

up:
	kind create cluster --config kind-config.yaml
	kubectl apply -f https://github.com/kubernetes-sigs/metrics-server/releases/latest/download/components.yaml
	kubectl patch deployment metrics-server -n kube-system --type='json' -p='[{"op":"add","path":"/spec/template/spec/containers/0/args/-","value":"--kubelet-insecure-tls"}]'

deploy:
	docker build -t pulsegate-api:local ./app
	kind load docker-image pulsegate-api:local --name pulsegate
	helm upgrade --install pulsegate-api ./helm/pulsegate-api

monitor:
	helm repo add prometheus-community https://prometheus-community.github.io/helm-charts
	helm repo update
	helm show crds prometheus-community/kube-prometheus-stack --version $(MONITORING_CHART_VERSION) \
		| kubectl apply --server-side -f -
	kubectl wait --for=condition=Established --timeout=90s \
		crd/servicemonitors.monitoring.coreos.com crd/prometheusrules.monitoring.coreos.com
	helm upgrade pulsegate-api ./helm/pulsegate-api --reuse-values
	helm upgrade --install monitoring prometheus-community/kube-prometheus-stack \
		--version $(MONITORING_CHART_VERSION) -n monitoring --create-namespace --wait -f monitoring/alertmanager-values.yaml
	kubectl apply -f monitoring/prometheus-rule.yaml

test-load:
	k6 run loadtest/spike.js

down:
	kind delete cluster --name pulsegate
