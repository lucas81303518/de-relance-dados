# Dados de cada patch do De Relance

O [De Relance](https://derelance.com.br) é um app para quem joga League of Legends. Ele lê daqui, sozinho, as regras e as mudanças de cada patch, para acompanhar o jogo sem precisar de versão nova.

- `formato-1/<patch>.json`: um arquivo por patch, com as regras (itens que não cabem juntos, quem cura muito, o que cada item responde) e o que foi fortalecido ou enfraquecido. É só dado: nada dele é executado pelo app.
- `gerador/`: o programa que escreve esses arquivos, em Python, só com a biblioteca padrão. Compara os números do jogo de dois patches seguidos, tirados do Data Dragon e do CommunityDragon. O que não dá para deduzir com segurança fica em `gerador/manual.json`.
- `.github/workflows/dados.yml`: a cada 6 horas, vê se saiu patch novo e escreve o arquivo. O que precisa dos olhos de uma pessoa vira a issue "Conferir os dados do patch".

O gerador só afirma o que sai dos números. Mudança que ele não sabe explicar aparece como "Outras mudanças", nunca como um chute, e nenhum texto das notas oficiais é copiado.

Rodar à mão:

```
python3 -m gerador --todos 2
```

De Relance isn't endorsed by Riot Games and doesn't reflect the views or opinions of Riot Games or anyone officially involved in producing or managing Riot Games properties. Riot Games, and all associated properties are trademarks or registered trademarks of Riot Games, Inc.
