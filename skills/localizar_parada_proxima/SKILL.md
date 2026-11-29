
---
name: localizar_parada_proxima
description: Localiza paradas de ônibus por proximidade, nome ou identificador utilizando as bases geográficas BUS2 e GeoNatal.
---

# Localização de paradas

Quando o usuário solicitar uma parada:

1. Identifique qual informação de localização está disponível.

2. Se houver latitude e longitude:
   - Utilize a ferramenta cujo nome termina em `buscar_paradas`.
   - Informe o limite de resultados.
   - Apresente a distância em metros.

3. Se houver nome ou referência textual:
   - Utilize a ferramenta cujo nome termina em `buscar_paradas_por_nome`.

4. Se houver identificador:
   - Utilize a ferramenta cujo nome termina em `buscar_parada_por_id`.

5. Não invente coordenadas ou distâncias.

6. Se não houver localização suficiente, solicite ao usuário uma referência de localização.

7. Diferencie os registros de BUS2 e GeoNatal quando necessário.

8. Não confunda logradouros de itinerários das OSOs com paradas efetivamente atendidas.

Explique os resultados de forma clara.
