USUARIO ?= SEU_USUARIO
IMG = seguranca-residencial-iot:1.0

.PHONY: certs up down logs painel teste teste-completo bateria push

certs:
	./scripts/gerar_certs.sh && ./scripts/criar_usuarios.sh

up:
	docker compose up -d --build mosquitto atuador monitor sensores

down:
	docker compose down

logs:
	docker compose logs -f monitor atuador

painel:
	docker compose run --rm painel

teste:
	docker compose run --rm simulador testes/teste_acl.py
	docker compose run --rm simulador testes/teste_cenarios.py

teste-completo:
	docker compose run --rm simulador testes/teste_acl.py
	docker compose run --rm simulador testes/teste_cenarios.py --completo

bateria:
	docker compose run --rm simulador src/bateria.py

push:
	docker tag $(IMG) $(USUARIO)/seguranca-residencial-iot:1.0
	docker push $(USUARIO)/seguranca-residencial-iot:1.0
