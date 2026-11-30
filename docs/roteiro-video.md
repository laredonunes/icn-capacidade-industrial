# Roteiro do vídeo (até 3 minutos)

Para o envio do Hack Brasil 2026: até 3 minutos, acessível sem login, mostrando
o produto funcionando. Os tempos somam 2:50, deixando 10 s de margem.

## Antes de gravar

- Conector ligado com uma impressora simulada online (ou uma máquina real), para
  o marketplace mostrar máquina "Pronta".
- Duas contas, ou uma só fazendo os dois papéis:
  - **fornecedor**: máquina publicada e CNPJ em *Empresa e ERP*;
  - **cliente**: CNPJ e "liberar o pagamento só com a NFS-e" marcados, e
    créditos na carteira.
- Um G-code curto, fatiado no OrcaSlicer ou no Cura, para o tempo vir do
  fatiador. Velocidade do simulador alta (`sim_speed`) para a impressão terminar
  durante a gravação.
- Abas abertas na ordem das cenas: página inicial, marketplace, página da
  máquina, reservas, página da máquina do fornecedor, recibo, documentação da
  integração.
- Navegador sem outras abas, extensões e favoritos à mostra; zoom em 110% para
  ler bem no vídeo.

## Cenas

| Tempo | Tela | Fala |
|---|---|---|
| 0:00–0:20 | Página inicial | "Milhares de impressoras 3D passam a maior parte do tempo paradas. Do outro lado, quem precisa de uma peça não sabe onde imprimir, se a peça cabe na máquina e quanto tempo leva. O ICN Capacidade Industrial liga as duas pontas." |
| 0:20–0:45 | Conector (tela do app) e *Minhas máquinas* | "O fornecedor instala o conector ao lado das máquinas. Ele fala com Klipper, OctoPrint e Creality K1, funciona atrás do roteador sem abrir porta e já lê da máquina o tamanho da mesa. O dono só define preço, região e agenda." |
| 0:45–1:20 | Marketplace → página da máquina → envio do G-code | "Quem precisa da peça escolhe a máquina e envia o arquivo antes de reservar. A plataforma lê o G-code: diz quanto tempo leva, confere se a peça cabe na mesa e já marca os horários necessários. Os créditos ficam bloqueados até a peça ficar pronta." |
| 1:20–1:50 | Máquina imprimindo (status ao vivo) → recibo em `/recibo/?id=...` | "No horário, a máquina baixa o arquivo sozinha, confere o hash e imprime. No fim, o conector gera um recibo com o hash do arquivo e da telemetria. A plataforma confere o recibo contra a reserva, e qualquer pessoa pode verificar essa prova." |
| 1:50–2:25 | Reservas: *Aguardando nota fiscal* → fornecedor envia a NFS-e → nota aprovada | "Para empresas com ERP, o pagamento só sai com a nota fiscal. A plataforma pede a NFS-e com os dados certos, o fornecedor envia o XML, e ela confere CNPJs, valor e código da reserva antes de liberar o pagamento. O ERP do cliente recebe a nota e a prova de produção juntas, por webhook." |
| 2:25–2:40 | Documentação `/integracao-erp` (rolar rápido) | "Tudo isso tem API e documentação aberta para integrar qualquer ERP." |
| 2:40–2:50 | Página inicial com os links | "ICN Capacidade Industrial: capacidade produtiva ociosa virando produção verificada. Código aberto, no ar e pronto para testar." |

Com o copiloto de engenharia, a cena de 0:45–1:20 começa por ele: a pessoa
digita "preciso de uma peça de 15 × 8 × 4 cm em PETG em São Paulo" e o copiloto
devolve as máquinas que servem, com o motivo e o link para reservar. Fala: "Quem
não sabe qual máquina usar descreve a peça em português; a IA só entende o
pedido, e a plataforma escolhe entre as máquinas reais." Encurte a cena da
documentação para compensar.

## Cuidados

- Falar só do que o sistema faz hoje. Não dizer que o recibo é "assinado e
  conferido" nem que a telemetria detecta falhas: a plataforma confere os
  hashes, a máquina e a reserva.
- Chamar de **créditos de hora-máquina**, nunca de token de investimento, e
  dizer que a compra de créditos é simulada nesta versão, se a carteira aparecer.
- Não mostrar e-mail, chaves (`icn_ck_`, `icn_ek_`, `whsec_`) nem dados pessoais
  reais. Usar CNPJs de teste.
- Gravar em 1080p, com o microfone perto. Se a fala passar do tempo, corte frases,
  não acelere o vídeo.
- Publicar como não listado (YouTube) ou com link público (Drive) e abrir o link
  numa janela anônima para confirmar que funciona sem login.
