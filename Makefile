CLUSTER ?= lab
IMAGE   ?= orders-api:ci
HELM    = helm upgrade --install orders chart/orders-api -f chart/orders-api/values-kind.yaml --atomic --wait

.PHONY: test lint cluster image deploy smoke upgrade break destroy

test:        ## unit tests
	pytest -q

lint:        ## python + chart lint
	ruff check .
	helm lint chart/orders-api

cluster:     ## create the 3 node kind cluster and the lab database
	kind create cluster --name $(CLUSTER) --config deploy/kind/cluster.yaml
	kubectl apply -f deploy/kind/postgres.yaml
	kubectl rollout status statefulset/postgres --timeout=120s

image:       ## build the image and load it into kind
	docker build -t $(IMAGE) .
	kind load docker-image $(IMAGE) --name $(CLUSTER)

deploy:      ## install v1
	$(HELM) --set appVersion=v1 --timeout 3m

smoke:
	./scripts/smoke.sh v1

upgrade:     ## roll out v2 (run scripts/loadcheck.py in another terminal to watch for drops)
	$(HELM) --set appVersion=v2 --timeout 3m

break:       ## ship a release that can never become ready; Helm rolls it back
	-$(HELM) --set appVersion=v3-broken --set failReady=true --timeout 75s
	helm history orders

destroy:
	kind delete cluster --name $(CLUSTER)
