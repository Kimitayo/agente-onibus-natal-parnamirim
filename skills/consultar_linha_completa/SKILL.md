
---
name: consultar_linha_completa
description: Consulta horários, itinerários, empresa, vigência e características operacionais de uma linha de ônibus, conferindo os dados estruturados com os documentos oficiais das OSOs pelo RAG.
---

# Consulta completa de linha

Quando o usuário solicitar informações de uma linha:

1. Identifique o código da linha.
2. Utilize a ferramenta MCP cujo nome termina em `consultar_linha_conferida`.
3. Escolha o tipo de consulta:
   - `identificacao`: identificação e características.
   - `horarios`: partidas programadas.
   - `itinerarios`: logradouros e sentidos.
   - `completa`: consulta conjunta.

4. Utilize a conferência entre os dados estruturados e o RAG.

5. Observe:
   - Número da OSO.
   - Empresa.
   - Vigência.
   - Período de operação.
   - Páginas e trechos documentais.
   - Resultado da conferência.

6. Nunca misture horários ou itinerários de OSOs diferentes.

7. Se existirem várias vigências, apresente-as separadamente.

8. Se a conferência estiver incompleta, informe isso ao usuário.

9. Nunca substitua informações operacionais ausentes pelos CSVs históricos.

10. Não apresente horários programados como previsões em tempo real.

A resposta deve ser organizada e apresentar a origem documental das informações.
