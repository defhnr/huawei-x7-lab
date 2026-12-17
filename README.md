# Huawei MA5800-X7 Virtual Lab

> [!WARNING]
> **Projeto em desenvolvimento.** Este simulador educacional é independente, sem vínculo oficial com a Huawei ou a FiberSchool. Implementa parte da CLI da MA5800. Comandos, mensagens e parâmetros de fábrica podem divergir da versão V100R022C11 SPC200. O laboratório não gera tráfego GPON, OMCI ou PPPoE real. Use apenas dados fictícios e confira as [limitações conhecidas](#testes-e-limitações) antes de iniciar.

![Capa do Huawei X7 Lab: OLT e terminal de estudo](docs/cover.svg)

Simulador independente em Python para praticar configuração GPON/FTTH durante as aulas da FiberSchool. A identidade exibida é SmartAX MA5800-X7, MA5800V100R022C11, SPC200, programa e dados na Area A, frame 0. Não contém firmware nem estabelece conexão com uma OLT. Os dados são locais.

## Início rápido no Windows 10 x64

Extraia o ZIP inteiro antes de abrir os arquivos. Instale [uv](https://docs.astral.sh/uv/getting-started/installation/) e escolha como praticar:

| Arquivo | Como funciona |
|---|---|
| **praticar.bat** | Abre a CLI diretamente na janela. Não precisa de OpenSSH, PuTTY, porta de rede ou senha de conexão. É o caminho mais simples para começar. |
| **iniciar.bat** | Inicia o servidor SSH local. Use uma segunda janela ou PuTTY/MobaXterm para se conectar, como nas instruções abaixo. |

Os dois modos usam o mesmo banco e os mesmos comandos de configuração. O instalador prepara Python 3.12 quando precisa criar um ambiente novo; um ambiente existente com Python 3.11 ou superior é preservado. A instalação inicial pode exigir internet. Com as dependências prontas, a prática é offline. Nenhum dos arquivos apaga a pasta de dados.

No console direto, digite `?` ou `display ?` e pressione Enter para ajuda. `quit` sobe um nível; no modo usuário, encerra o console. Ctrl+C cancela a entrada atual. TAB, histórico por setas e paginação próprios do simulador continuam exclusivos do modo SSH; o console direto usa a edição normal do terminal.

Para instalar manualmente em uma cópia nova pelo PowerShell, use os comandos abaixo. A revisão 0.2.0 foi testada em CPython 3.12.16 com AsyncSSH 2.24.2, em Linux. Os lançadores `.bat` foram revisados, mas sua execução nativa no Windows ainda precisa de validação.

```powershell
uv venv --python 3.12
uv pip install --python .venv\Scripts\python.exe -r pyproject.toml
.\.venv\Scripts\python.exe -m lab console
```

Para usar SSH, habilite o cliente OpenSSH do Windows ou use PuTTY/MobaXterm. Execute **iniciar.bat** ou:

```powershell
.\.venv\Scripts\python.exe -m lab
```

Em **outra janela** do PowerShell ou CMD, execute

```text
ssh -p 6001 lab@127.0.0.1
```

Confirme a chave local na primeira conexão. A senha é **lab**. Em clientes gráficos use SSH, host 127.0.0.1, porta 6001, usuário lab e terminal interativo VT100/xterm. A chave fica em `data/host_key`. A escuta é exclusiva de loopback. Qualquer usuário local com essas credenciais pode alterar o cenário. Use apenas dados fictícios.

O acesso é separado da configuração interna. IPs, usuários virtuais, rotas, remoção de placas e falhas de alimentação não bloqueiam o SSH. A implementação usa AsyncSSH diretamente. O módulo SmartAX do SIMNOS 3.0.1 instalado foi consultado como referência para a tabela de placas. O projeto não importa nem modifica o SIMNOS.

### Porta ocupada e cenários separados

Se a porta 6001 já estiver em uso, o servidor mostra uma orientação e encerra. Você pode usar o console direto ou escolher outra porta; não é necessário encerrar processos desconhecidos:

```powershell
.\iniciar.bat --port 6002
```

Na outra janela, conecte com `ssh -p 6002 lab@127.0.0.1`. A escuta continua restrita a 127.0.0.1.

Para manter uma aula separada, use `--data-dir` antes do comando externo:

```powershell
.\praticar.bat --data-dir "data\Aula 02"
.\.venv\Scripts\python.exe -m lab --data-dir "data\Aula 02" show
.\.venv\Scripts\python.exe -m lab --help
```

Todos os comandos de uma mesma aula devem usar a mesma pasta. O local padrão continua `data/` dentro do projeto. Uma pasta nova inicia um laboratório zerado; abrir uma pasta existente retoma o progresso. Para atualizar uma instalação antiga, feche o laboratório, faça uma cópia da pasta `data` e substitua somente os fontes, sem apagar seus dados. O ZIP distribuído não inclui banco, chave SSH nem checkpoints.

## Primeiro acesso

```text
display version
display board 0
enable
display current-configuration
config
```

O prompt passa de `huawei>` para `huawei#` e `huawei(config)#`. Use `quit` para subir um nível, `return` para voltar ao privilegiado e `disable` para o modo usuário. No modo usuário, `quit` encerra a sessão. Use `?` após um espaço para listar os próximos termos, TAB para completar, ↑/↓ para histórico, ←/→ para editar, espaço para avançar na paginação e Q para sair da listagem. Abreviações precisam ser inequívocas. Prefira `disp`, pois `dis` também pode iniciar `disable`. Comandos desconhecidos ou incompletos geram erro.

Na primeira execução não existem clientes, ONTs físicas, VLANs, perfis, service-ports, endereços, rotas, usuários internos ou uplinks configurados. O banco representa apenas a configuração do aluno. Os dois marcadores `#` sem comandos entre eles indicam essa condição. Não foram inseridos perfis reservados, VLANs ou IPs nativos sem comprovação para o patch.

| Slots | Componente simulado | Comportamento inicial do laboratório |
|---|---|---|
| 0, 4–7 | Vazios | Sem placa |
| 1–3 | H901GPSF | 16 GPON por placa, portas 0–15, Auto_find |
| 8, 9 | H901MPLA | Ativa e reserva, quatro uplinks 0–3 por placa |
| 10, 11 | H901PILA | Alimentação redundante |

Os modelos são compatíveis com a família X7 segundo a apresentação técnica indicada abaixo. A posição segue o cenário solicitado. Detecção instantânea, confirmação manual de placas GPON, estados das controladoras, nome inicial e limites são aproximações. A referência completa de fábrica R022C11 SPC200 não foi validada.

## Exercício opcional do zero

Nada deste exercício é executado automaticamente. Após `enable` e `config`, na sessão SSH, confirme a placa 1 e crie um serviço bridge. O número 100 coincide nas duas pontas por simplicidade.

```text
board confirm 0/1
vlan 100 smart
port vlan 100 0/8 0
dba-profile add profile-id 10 profile-name NET type4 max 102400
ont-lineprofile gpon profile-id 10 profile-name LP
tcont 1 dba-profile-id 10
gem add 1 eth tcont 1
gem mapping 1 0 vlan 100
commit
quit
ont-srvprofile gpon profile-id 10 profile-name SP
ont-port eth 1
commit
quit
interface gpon 0/1
port 0 ont-auto-find enable
```

Em outro terminal local na raiz do projeto, conecte os cabos virtuais. Todos os exemplos externos abaixo funcionam no PowerShell e no CMD.

```powershell
.\.venv\Scripts\python.exe -m lab link 0/8/0 on
.\.venv\Scripts\python.exe -m lab connect 0/1/0 4857544312345678 HG8010H
```

Na sessão SSH, ainda na interface GPON, confira o SN e faça o provisionamento.

```text
display ont autofind 0
ont add 0 0 sn-auth 4857544312345678 omci ont-lineprofile-id 10 ont-srvprofile-id 10 desc "Teste FTTH"
ont port native-vlan 0 0 eth 1 vlan 100 priority 0
display ont info 0 0
display ont optical-info 0 0
quit
service-port 1 vlan 100 gpon 0/1/0 ont 0 gemport 1 multi-service user-vlan 100 tag-transform translate
display service-port all
save
```

A ONT sai da descoberta após o cadastro. O serviço deve mostrar `bridge` e `up` com o uplink conectado. O cadastro por SN também admite pré-provisionamento offline. O serviço exige uma ONT cadastrada, VLAN existente e GEM com mapeamento da user-VLAN. Para desfazer, remova primeiro vínculos MAC e `undo service-port 1`, depois entre em `interface gpon 0/1` e execute `ont delete 0 0`. Isso mantém o cabo físico conectado.

### Variação com WAN lógica

Para praticar a configuração de roteamento após o exercício, entre em `interface gpon 0/1` e use exclusivamente dados fictícios.

```text
ont ipconfig 0 0 ip-index 0 pppoe vlan 100 priority 0 user-account username ficticio password lab
ont internet-config 0 0 ip-index 0
ont port route 0 0 eth 1 enable
quit
display service-port 1
```

Somente a senha literal `lab` é aceita nessa simulação e aparece na configuração. Também existe a variante `ont ipconfig 0 0 ip-index 1 dhcp vlan 100 priority 0`. O campo Mode indica a intenção de configuração. Não há autenticação PPPoE, concessão DHCP, OMCI, NAT, transmissão óptica ou encaminhamento de pacotes.

## Bancada física

Execute `.\.venv\Scripts\python.exe -m lab` seguido dos argumentos da tabela. O servidor lê o mesmo banco a cada comando. A ferramenta não provisiona ONTs.

| Argumentos de exemplo | Efeito |
|---|---|
| `show` | Lista slots, links e unidades físicas |
| `slot 4 on` ou `slot 4 off` | Insere ou remove a placa prevista para o slot. Slots 1–7 aceitam GPSF. O slot 0 fica vazio |
| `slot 10 off` | Retira uma fonte. Sem as duas fontes, as placas ficam indisponíveis |
| `link 0/8/0 off` | Desconecta o uplink. Use on para reconectar |
| `connect 0/1/0 4857544312345678 HG8010H` | Conecta uma unidade ligada. Modelos HG8010H (1 ETH), HG8245H ou EG8145V5 (4 ETH) |
| `set 4857544312345678 power off` | Dying Gasp. Use on para ligar |
| `set 4857544312345678 cut on` | Rompimento e LOS. Use off para reparar |
| `set 4857544312345678 rx -22` | Potência RX em dBm antes da perda adicional |
| `set 4857544312345678 loss 10` | Atenuação adicional em dB. Zero remove a perda |
| `set 4857544312345678 tx 2` | Potência TX em dBm |
| `set 4857544312345678 temp 40` | Temperatura em °C |
| `set 4857544312345678 meters 2100` | Distância em metros |
| `set 4857544312345678 mbps 1300` | Demanda upstream sintética em Mbit/s |
| `disconnect 4857544312345678` | Remove a unidade física e suas medições. Preserve o cadastro e reconecte o mesmo SN para simular retorno |

Use SN fictício de 16 hexadecimais ou quatro letras e oito hexadecimais. No modelo, RX efetivo abaixo de −28 dBm gera LOS e demanda agregada de ONTs online a partir de 1244 Mbit/s gera saturação. São critérios didáticos, sem cálculo de orçamento óptico ou escalonamento DBA. A incompatibilidade de perfil compara a quantidade de ETH com o modelo. As 300 transições de alarme mais recentes ficam no histórico.

## Comandos disponíveis

A ajuda contextual mostra as formas aceitas no modo atual. Escreva parâmetros na mesma linha, exceto nas confirmações e na criação de usuário.

| Modo | Operações e exemplos |
|---|---|
| Usuário | `display version`, `display time`, `display board 0`, `display board 0/1`, `enable` |
| Privilegiado | `config`, `save`, `erase flash data`, `reboot`, `disable` |
| Consultas privilegiadas | `display current-configuration`, `display saved-configuration`, `display vlan all` ou ID, `display ip interface brief`, `display ip routing-table`, `display terminal user all`, `display link-aggregation all` |
| Diagnóstico | `display alarm active all`, `display alarm history all`, `display ont autofind all`, `display ont info by-sn 4857544312345678`, `display service-port all`, por índice ou `port 0/1/0` |
| Configuração | `sysname LAB`, `time 12:00:00 2026-01-01`, `terminal user name`, `terminal user delete aluno1`, `board confirm 0` ou por slot |
| Rede | `vlan 100 smart` ou standard, `port vlan 100 0/8 0`, `interface meth 0`, `interface vlanif 100`, `ip route-static 0.0.0.0 0 192.0.2.1`, `link-aggregation 0/8 0-1 ingress workmode lacp-static` |
| Interfaces | `ip address 192.0.2.2 255.255.255.0`, `undo ip address`. Em `interface mpu 0/8` use `auto-neg 0 disable` ou enable e `display port state all` |
| MAC | `mac-address static service-port 1 0200-1234-5678`, forma com `undo`, `display mac-address` e filtro `service-port 1` |
| Perfis | DBA type1–type5, line e srv por nome ou ID. Consulte com `display dba-profile all`, `display ont-lineprofile gpon all`, `display ont-srvprofile gpon all` ou troque all por `profile-id 10`. Remoção com `dba-profile delete profile-id 10` e equivalente para os demais |
| Edição | T-CONT por ID ou nome do DBA, GEM Ethernet e mapping por VLAN, formas com undo. Serviço com `ont-port eth adaptive` ou número e `port vlan eth 1 translation 100 user-vlan 50`. Use `commit` antes de sair |
| GPON | Além do exercício, `display port state 0`, `display ont info 0 all`, `ont modify 0 0 desc Teste`, mudança de perfil por ID e `port 0 ont-auto-find disable` |

As formas de remoção incluem `undo port vlan 100 0/8 0`, `undo vlan 100`, `undo ip route-static` com os mesmos argumentos e `undo link-aggregation 0/8 0-1`. A remoção de objetos em uso é bloqueada em dependências como DBA → linha → ONT → serviço → MAC.

## Aulas, backup e restauração

O SQLite em `data/lab.db` preserva a execução a cada comando aceito. Fechar o programa e abrir novamente retoma a aula, mesmo antes de `save`. Edições de perfil sem `commit` pertencem apenas à sessão. O comando SSH `save` copia a configuração para a área salva. O reboot virtual recarrega essa cópia, preservando a bancada física. `erase flash data` com confirmação limpa apenas a área salva. O relógio usa um deslocamento em relação ao Windows.

Use o mesmo prefixo externo da bancada física.

| Argumentos | Resultado |
|---|---|
| `checkpoint "Aula 01"` | Grava execução, área salva, usuários simulados, relógio, eventos e bancada. O nome deve ser novo |
| `list` | Lista nomes |
| `restore "Aula 01"` | Substitui o cenário ativo pelo checkpoint |
| `export aula.json` | Exporta a configuração em execução como lista de comandos. Requer arquivo novo |
| `import aula.json` | Reexecuta e valida uma exportação do simulador antes de trocar a execução. Mantém usuários locais, área salva e bancada. Use save para persistir no reboot |
| `reboot` | Descarta alterações posteriores ao último save |
| `factory --confirm` | Zera execução, área salva, eventos, usuários internos, relógio e bancada. Preserva checkpoints e chave SSH |

Após uma troca de cenário externa, o próximo comando de cada sessão antiga é descartado e o prompt volta ao modo usuário. Reconecte ou aguarde a mensagem de reinício antes de continuar. O JSON não inclui usuários, chaves, estado físico ou histórico. Para uma cópia integral externa, encerre o servidor e copie `data/lab.db` com o programa parado.

## Testes e limitações

Execute `.\.venv\Scripts\python.exe -m unittest -v`. Os testes usam bancos temporários e portas locais livres escolhidas pelo sistema; não disputam a porta 6001 do seu laboratório. O roteiro cobre inicialização limpa, erros, edição concorrente, bridge, tradução, WAN lógica, dependências, descoberta, falhas, restauração, persistência, prática no console, diretório separado e sessões SSH reais. Não exige uma OLT e não acessa seus dados de aula.

### Revisão 0.2.0 — 17/12/2026

- Console direto e arquivo `praticar.bat`, mantendo o modo SSH original.
- Opções `--port`, `--data-dir` e `--help`, com instruções para porta ocupada e ausência do uv.
- Instalação das dependências no Python específico da pasta `.venv`.
- Testes SSH com portas dinâmicas e cobertura dos novos fluxos; 19 testes passaram na revisão e na cópia extraída do pacote final.
- O estado inicial e o formato do banco foram preservados. Não foram adicionados clientes, configurações prontas, firmware ou conexão a equipamentos reais.

- A CLI cobre um subconjunto. Prompts, texto de erro, tabelas, confirmações, IDs automáticos, faixas de valores e fluxos interativos são aproximações. A sintaxe exata do curso e a imagem SPC200 não foram comparadas em hardware. Não há garantia de compatibilidade com todos os comandos das aulas.
- Sem CLI completa de AAA, níveis de usuário, SNMP, QoS/traffic tables, multicast, IPv6, atualização de firmware, TFTP/FTP, scripts em lote ou pipeline de filtros. Usuários simulados têm senha derivada com sal e não autenticam no SSH. Nenhuma senha de provedor deve ser usada.
- Sem aprendizado MAC dinâmico, negociação LACP, failover temporizado, tabela de rotas conectadas, tráfego ou telemetria real. O grupo LACP registra um intervalo por placa. O estado do serviço considera ONT, perfil e presença de uplink na VLAN. O diagnóstico de VLAN nativa é simplificado.
- Limites didáticos incluem VLAN 1–4094, ONT-ID 0–127, perfis 0–1023, T-CONT 1–7, GEM 0–31 e linhas interativas de até 512 caracteres. Uma WAN de internet e um intervalo roteado por ONT. O serviço não implementa todos os modos de tags, autenticação LOID, perfis nativos ou comandos OMCI.

## Referências e grau de confiança

- [Huawei, ficha oficial MA5800](https://carrier.huawei.com/dam/asset/view/ma5800-en.pdf) para plataforma, controladoras e uplinks. [Huawei, diagnóstico de ONUs](https://info.support.huawei.com/network/ptmngsys/Web/tsrev_access/en/content/access/16_gpononu_failure_to_go_online/trouble_515105.html) para associação de SN, porta e descoberta.
- [Apresentação técnica MA5800, cópia hospedada por terceiro](https://aleashop.es/documentacion/MA5800-Product.pdf#page=12) para as placas. [Commissioning and Configuration Guide V100R017C00](https://www.scribd.com/document/520168578/MA5800-V100R017C00-Commissioning-and-Configuration-Guide-01) para configuração e GPON. [Security Hardening and Maintenance Guide](https://www.scribd.com/document/741036857/MA5800-Security-Hardening-and-Maintenance-Guide-08) para vínculos MAC. Esses guias estão em espelhos externos e não certificam o patch solicitado.
- [Material de treinamento MA5800](https://ro.scribd.com/document/446055033/GPON-MA5800), [exemplos de provisionamento](https://contrololt.com/docs/huawei-ma5800) e [exemplos de WAN](https://iatecnologia.net/como-provisionar-onu-olt-huawei/) complementam os exemplos de CLI. As variantes apoiadas apenas em material secundário precisam de conferência na referência específica da versão.

