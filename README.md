# Huawei MA5800-X7 Virtual Lab

> [!WARNING]
> **Projeto em desenvolvimento.** Este simulador educacional é independente, sem vínculo oficial com a Huawei ou a FiberSchool. Implementa parte da CLI da MA5800. Comandos, mensagens e parâmetros de fábrica podem divergir da versão V100R022C11 SPC200. O laboratório não gera tráfego GPON, OMCI ou PPPoE real. Use apenas dados fictícios e confira as [limitações conhecidas](#testes-e-limitações) antes de iniciar.

![Capa do Huawei X7 Lab: OLT e terminal de estudo](docs/cover.svg)

Simulador independente em Python para praticar configuração GPON/FTTH durante as aulas da FiberSchool. A identidade exibida é SmartAX MA5800-X7, MA5800V100R022C11, SPC200, programa e dados na Area A, frame 0. Não contém firmware nem estabelece conexão com uma OLT. Os dados são locais.

## Início rápido no Windows 10 x64

Extraia o ZIP inteiro antes de abrir os arquivos. Instale [uv](https://docs.astral.sh/uv/getting-started/installation/) e escolha como praticar:

| Arquivo | Como funciona |
|---|---|
| **praticar.bat** | Abre o console diretamente na janela, com login local. Não precisa de OpenSSH, PuTTY ou porta de rede. É o caminho mais simples para começar. |
| **iniciar.bat** | Inicia o servidor SSH local. Use uma segunda janela ou PuTTY/MobaXterm para se conectar, como nas instruções abaixo. |

Os dois modos usam o mesmo banco e os mesmos comandos de configuração. O instalador prepara Python 3.12 quando precisa criar um ambiente novo; um ambiente existente com Python 3.11 ou superior é preservado. A instalação inicial pode exigir internet. Com as dependências prontas, a prática é offline. Nenhum dos arquivos apaga a pasta de dados.

No console direto, digite `?` ou `display ?` e pressione Enter para ajuda. `quit` sobe um nível; no modo usuário, encerra o console. Ctrl+C cancela a entrada atual. TAB, histórico por setas e paginação próprios do simulador continuam exclusivos do modo SSH; o console direto usa a edição normal do terminal.

Para instalar manualmente em uma cópia nova pelo PowerShell, use os comandos abaixo. A revisão 0.3.1 foi testada em CPython 3.12.16 com AsyncSSH 2.24.2, em Linux. Os lançadores `.bat` foram revisados, mas sua execução nativa no Windows ainda precisa de validação.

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
ssh -p 6001 root@127.0.0.1
```

Confirme a chave local na primeira conexão. O usuário inicial é **root** e a senha inicial é **admin123**, tanto no console direto quanto no SSH. Antes de usar a CLI, o laboratório exige uma nova senha e sua confirmação. Depois disso, use a senha escolhida. A credencial antiga `lab` / `lab` deixou de ser utilizada.

Use uma senha fictícia de 12 a 128 caracteres ASCII, com maiúscula, minúscula, número e símbolo, sem espaços. A senha não aparece durante a digitação. Usuários criados com `terminal user name` também podem entrar no console e no SSH local e devem trocar a senha no primeiro acesso. Usuários antigos preservam suas credenciais e recebem nível Administrator quando não têm um nível cadastrado.

### Usuários locais

O cadastro por `terminal user name` pede nome, senha, confirmação, perfil, nível, número de reentradas e informação adicional. Depois pergunta se deseja cadastrar outro usuário. Senhas e campos inválidos podem ser corrigidos no mesmo fluxo. Ctrl+C cancela o cadastro incompleto.

O perfil disponível é `root`, selecionado por padrão ao pressionar Enter. O nome do perfil não concede o acesso especial da conta `root`. Os níveis abaixo são aplicados pela CLI como um modelo didático:

| Nível | Permissões no simulador |
|---|---|
| 1 — Common User | Consultas e navegação entre os modos de consulta |
| 2 — Operator | Configuração de rede e serviços FTTH; sem gestão de contas, `sysman`, relógio, reboot ou limpeza da configuração salva |
| 3 — Administrator | Administração dos comandos suportados; cria e remove apenas contas de nível inferior |

A conta inicial `root` pode criar administradores e não pode ser removida. `display terminal user all` ou `display terminal user name NOME` mostra nível, perfil, reentradas e informação adicional. O limite de reentradas (0–4) é registrado como dado cadastral; o laboratório ainda não limita as sessões simultâneas por esse valor. Perfis personalizados e a autorização completa de uma OLT não estão implementados.

Em clientes gráficos use SSH, host 127.0.0.1, porta 6001, usuário root e terminal interativo VT100/xterm. A chave fica em `data/host_key`. A escuta é exclusiva de loopback. Qualquer usuário local com credenciais válidas pode alterar o cenário. Use apenas dados fictícios.

O transporte SSH local é separado dos serviços simulados da OLT. IPs, rotas, remoção de placas, falhas de alimentação e os comandos `sysman service` não abrem nem fecham o servidor real do laboratório. Telnet não é aberto: seu estado é apenas registrado na configuração. A implementação usa AsyncSSH diretamente. O módulo SmartAX do SIMNOS 3.0.1 foi consultado como referência para a tabela de placas; o projeto não importa nem modifica o SIMNOS.

### Porta ocupada e cenários separados

Se a porta 6001 já estiver em uso, o servidor mostra uma orientação e encerra. Você pode usar o console direto ou escolher outra porta; não é necessário encerrar processos desconhecidos:

```powershell
.\iniciar.bat --port 6002
```

Na outra janela, conecte com `ssh -p 6002 root@127.0.0.1`. A escuta continua restrita a 127.0.0.1.

Para manter uma aula separada, use `--data-dir` antes do comando externo:

```powershell
.\praticar.bat --data-dir "data\Aula 02"
.\.venv\Scripts\python.exe -m lab --data-dir "data\Aula 02" show
.\.venv\Scripts\python.exe -m lab --help
```

Todos os comandos de uma mesma aula devem usar a mesma pasta. O local padrão continua `data/` dentro do projeto. Uma pasta nova inicia um laboratório zerado; abrir uma pasta existente retoma o progresso. Para atualizar uma instalação antiga, feche o laboratório, faça uma cópia da pasta `data` e substitua somente os fontes, sem apagar seus dados. O ZIP distribuído não inclui banco, chave SSH nem checkpoints.

## Como funciona

O laboratório começa zerado e grava os dados localmente. A ajuda contextual mostra os comandos aceitos em cada modo; use `?` ou `display ?`. No console direto, pressione Enter após a pergunta.

Use `enable` para acessar o modo privilegiado e `config` para entrar na configuração. `quit` sobe um nível, `return` volta ao privilegiado e `disable` retorna ao modo usuário. No modo usuário, `quit` encerra a sessão. Abreviações precisam ser inequívocas; prefira `disp`, pois `dis` também pode iniciar `disable`.

Na primeira execução não existem clientes, ONTs físicas, VLANs, perfis, service-ports, endereços, rotas, usuários adicionais ou uplinks configurados. O acesso inicial `root` é próprio do laboratório. Os dois marcadores `#` sem comandos entre eles indicam uma configuração vazia. Não foram inseridos perfis reservados, VLANs ou IPs nativos sem comprovação para o patch.

| Slots | Componente simulado | Comportamento inicial do laboratório |
|---|---|---|
| 0, 4–7 | Vazios | Sem placa |
| 1–3 | H901GPSF | 16 GPON por placa, portas 0–15, Auto_find |
| 8, 9 | H901MPLA | Ativa e reserva, quatro uplinks 0–3 por placa |
| 10, 11 | H901PILA | Alimentação redundante |

Os modelos são compatíveis com a família X7 segundo a apresentação técnica indicada abaixo. A posição segue o cenário solicitado. Detecção instantânea, confirmação manual de placas GPON, estados das controladoras, nome inicial e limites são aproximações. A referência completa de fábrica R022C11 SPC200 não foi validada.

## Recursos disponíveis

| Área | O que o simulador permite |
|---|---|
| Configuração | Placas, VLANs, interfaces, endereços IPv4, rotas estáticas, agregação com `add-member` e MAC estática |
| GPON/FTTH | Perfis DBA, T-CONT, GEM, perfis de linha e serviço, descoberta e FEC por porta ou em lote, cadastro de ONTs, service-ports e WAN lógica |
| Acesso | Login local, troca inicial de senha e configuração simulada de SSH, Telnet e senha extended BIOS |
| Diagnóstico | Consultas de configuração, placas, ONTs, potência óptica, serviços e alarmes simulados |
| Bancada virtual | Conectar e desconectar ONTs e uplinks, inserir ou retirar placas e alterar medições, alimentação e falhas |
| Persistência | Configuração em execução e salva, checkpoints e importação/exportação de configurações |

A bancada é controlada em outro terminal, na pasta do projeto, com `.\.venv\Scripts\python.exe -m lab` seguido de `show`, `slot`, `link`, `connect`, `disconnect` ou `set` e seus parâmetros. O comando `--help` apresenta as opções gerais. Se estiver usando `--data-dir`, informe a mesma pasta em todos os terminais.

A bancada representa as conexões físicas; o provisionamento é feito na CLI. Use apenas números de série fictícios. Os modelos de ONT simulados são HG8010H, HG8245H e EG8145V5. As medições e os alarmes são didáticos: não representam uma rede real.

### Compatibilidade com configurações iniciais

A partir da versão 0.3.0, o laboratório aceita VLAN sem tipo explícito, adotando `smart`, agregação com porta mestre e `add-member`, os comandos `sysman` de serviços e origem `any-interface`, FEC por porta e os comandos globais `xpon port ont-auto-find all` e `xpon ont-fec all`. As operações globais atuam nas placas GPON presentes e confirmadas. FEC é um estado de configuração simulado; não há correção real de bits.

A senha extended BIOS é configurada de forma interativa com `sysman security extended-bios password all`. O laboratório exige de 12 a 15 caracteres, usando as mesmas regras de composição das demais senhas, e armazena apenas uma derivação com sal. Não há BIOS real ou menu de recuperação implementado.

O cenário continua sendo a **MA5800-X7**. Materiais que usam a X2 com uplink em `0/3` precisam ser adaptados para `0/8` ou `0/9`; não há conversão silenciosa entre slots. O comando de modo combo é reconhecido, mas rejeitado com uma explicação nas placas H901GPSF, pois esta bancada implementa apenas GPON. Não há placa XGS-PON ou operação WDM simulada.

## Dados, backup e restauração

O SQLite em `data/lab.db` preserva a execução a cada comando aceito. Fechar e abrir o programa retoma o progresso, mesmo antes de `save`. Edições de perfil sem `commit` pertencem apenas à sessão. Na CLI, `save` copia a configuração para a área salva; o reboot virtual recarrega essa cópia e preserva a bancada física. `erase flash data`, com confirmação, limpa apenas a área salva.

Para uma cópia integral, feche o laboratório e copie a pasta `data`. Para atualizar o projeto, preserve essa pasta e substitua somente os fontes.

Bancos e checkpoints da versão 0.2 são migrados sem apagar a rede; exportações antigas com agregação por intervalo também são aceitas. O primeiro acesso após a atualização solicita a configuração da senha de `root`. Checkpoints incluem credenciais derivadas com sal; guarde suas cópias como dados locais.

A senha de `root` e a senha extended BIOS são preservadas em um reboot virtual, independentemente de `save`. `factory --confirm` também reinicia essas credenciais. Usuários adicionais seguem a configuração em execução e salva. A exportação JSON não contém senhas ou seus hashes.

Os controles abaixo são executados no terminal externo com o prefixo `.\.venv\Scripts\python.exe -m lab`:

| Argumento | Efeito |
|---|---|
| `checkpoint "Nome"` | Cria um checkpoint completo com nome novo |
| `list` | Lista checkpoints |
| `restore "Nome"` | Substitui o cenário ativo pelo checkpoint |
| `export arquivo.json` | Exporta a configuração em execução para um arquivo novo |
| `import arquivo.json` | Valida e importa uma exportação do simulador; mantém usuários, área salva e bancada |
| `reboot` | Descarta alterações posteriores ao último `save` |
| `factory --confirm` | Zera o cenário ativo; preserva checkpoints e chave SSH |

A exportação JSON não inclui usuários, chaves, bancada ou histórico. Após uma troca de cenário externa, o próximo comando das sessões antigas é descartado e o prompt volta ao modo usuário. Reconecte ou aguarde a mensagem de reinício antes de continuar.

## Testes e limitações

A versão 0.3.1 passou em **45 testes com CPython 3.12.16 e AsyncSSH 2.24.2, em Linux**, incluindo cadastro completo de usuários por SSH, validação de campos, permissões por nível, troca inicial de senha, migração de dados, configuração inicial e persistência. Os lançadores Windows foram revisados, mas a execução nativa ainda precisa de validação.

Para executar os testes após a instalação:

```powershell
.\.venv\Scripts\python.exe -m unittest -v
```

Os testes usam bancos temporários e portas locais escolhidas pelo sistema, sem acessar seus dados de aula ou disputar a porta 6001.

- A CLI cobre um subconjunto. Prompts, texto de erro, tabelas, confirmações, IDs automáticos, faixas de valores e fluxos interativos são aproximações. A sintaxe exata do curso e a imagem SPC200 não foram comparadas em hardware. Não há garantia de compatibilidade com todos os comandos das aulas.
- Sem CLI completa de AAA, perfis personalizados, limite efetivo de reentradas, SNMP, QoS/traffic tables, multicast, IPv6, atualização de firmware, TFTP/FTP, scripts em lote ou pipeline de filtros. Os níveis de acesso, as regras de senha e os fluxos de login são aproximações educacionais. Nenhuma senha de provedor deve ser usada.
- Sem aprendizado MAC dinâmico, negociação LACP, failover temporizado, tabela de rotas conectadas, tráfego ou telemetria real. Grupos LACP registram portas mestre e membros, sem negociar com outro equipamento. O estado do serviço considera ONT, perfil e presença de uplink na VLAN. O diagnóstico de VLAN nativa é simplificado.
- Limites didáticos incluem VLAN 1–4094, ONT-ID 0–127, perfis 0–1023, T-CONT 1–7, GEM 0–31 e linhas interativas de até 512 caracteres. Uma WAN de internet e um intervalo roteado por ONT. O serviço não implementa todos os modos de tags, autenticação LOID, perfis nativos ou comandos OMCI.

## Referências e grau de confiança

- [Huawei, ficha oficial MA5800](https://carrier.huawei.com/dam/asset/view/ma5800-en.pdf) para plataforma, controladoras e uplinks. [Huawei, diagnóstico de ONUs](https://info.support.huawei.com/network/ptmngsys/Web/tsrev_access/en/content/access/16_gpononu_failure_to_go_online/trouble_515105.html) para associação de SN, porta e descoberta.
- [Apresentação técnica MA5800, cópia hospedada por terceiro](https://aleashop.es/documentacion/MA5800-Product.pdf#page=12) para as placas. [Commissioning and Configuration Guide V100R017C00](https://www.scribd.com/document/520168578/MA5800-V100R017C00-Commissioning-and-Configuration-Guide-01) para configuração e GPON. [Security Hardening and Maintenance Guide](https://www.scribd.com/document/741036857/MA5800-Security-Hardening-and-Maintenance-Guide-08) para vínculos MAC. Esses guias estão em espelhos externos e não certificam o patch solicitado.
- [Material de treinamento MA5800](https://ro.scribd.com/document/446055033/GPON-MA5800), [exemplos de provisionamento](https://contrololt.com/docs/huawei-ma5800) e [exemplos de WAN](https://iatecnologia.net/como-provisionar-onu-olt-huawei/) complementam os exemplos de CLI. As variantes apoiadas apenas em material secundário precisam de conferência na referência específica da versão.
