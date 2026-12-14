# TabulaSUS

Ferramenta local para buscar, converter e tabular microdados ambulatoriais (SIA/SUS) e hospitalares (SIH/SUS) das unidades da Federação brasileiras.

## Baixar o TabulaSUS

Baixe `SPPtab-Setup.exe` na página de [Releases](https://github.com/lisandro12matheus-cmd/SPPtab/releases/latest) e abra o arquivo. O executável já contém o TabulaSUS, o TabulaStudio, o PHP e o Python necessários: ele prepara os componentes automaticamente e mostra primeiro a janela do TabulaSUS para verificar atualizações. Clique em **Abrir TabulaSUS** para iniciar o navegador; ele não abre sozinho. O TabulaStudio vem integrado e é instalado e atualizado junto com o TabulaSUS. A biblioteca de dados e os painéis salvos permanecem na conta do usuário para não serem perdidos quando o programa for atualizado. Não é necessário instalar XAMPP, PHP ou Python separadamente. A versão empacotada é destinada a Windows 64 bits.

O iniciador verifica em segundo plano se existe uma versão mais recente publicada no GitHub. Quando encontra uma atualização, mostra a opção **Atualizar**; o pacote integrado é baixado por HTTPS, conferido por SHA-256 e aplicado ao fechar o iniciador. TabulaSUS e TabulaStudio são atualizados juntos, em uma única operação. A biblioteca `data` e os demais dados do usuário ficam fora das pastas substituídas. Versões anteriores a v0.1.26 precisam ser atualizadas manualmente uma vez para receber esse mecanismo; a partir daí, as versões seguintes podem ser atualizadas pelo próprio TabulaSUS.

O TabulaSUS está em fase inicial e, nesta versão, trabalha com dados ambulatoriais e hospitalares das 27 unidades da Federação. No início, escolha uma UF no mapa ou na lista para seguir ao catálogo de **Tabulações prontas**. **Buscar arquivos** é uma opção separada no menu, logo abaixo do catálogo; ela usa a mesma localidade escolhida. A lista municipal vem da API oficial do [IBGE](https://servicodados.ibge.gov.br/api/docs/localidades), fica salva em cache neste computador e é opcional. Os arquivos DBC continuam sendo estaduais; a escolha do município só é aplicada depois, na tabulação. Se a lista municipal estiver indisponível, a busca estadual continua normalmente. É necessário acesso à internet para buscar arquivos e definições oficiais do DATASUS. A consulta usa primeiro o [serviço HTTPS de transferência de arquivos do DATASUS](https://datasus.saude.gov.br/transferencia-de-arquivos/) e recorre ao FTP público se necessário. Quando ambos estão indisponíveis, as competências já salvas continuam visíveis na biblioteca local.

O executável ainda não possui assinatura digital. O Windows pode mostrar um aviso de aplicativo não reconhecido na primeira execução. Confira se o download veio da página oficial do projeto e, se desejar, compare o SHA-256 com `SHA256SUM.txt` na mesma versão. Uma assinatura reconhecida exige um certificado de publicação para Windows.

## Fluxo de trabalho

1. **Selecionar DBC:** lista os arquivos que já estão na biblioteca. A busca da etapa anterior identifica arquivos íntegros e evita baixar cópias duplicadas.
2. **Converter para DBF:** converte o DBC selecionado para `uploads/CONVERTIDOS/...`. A tela acompanha o tamanho gravado e atualiza a barra de progresso enquanto o trabalho continua no servidor.
3. **Tabular dados:** a tela mostra listas pesquisáveis para linhas e colunas, além das medidas que podem ser calculadas. Na primeira abertura, pode levar mais tempo enquanto os recursos oficiais são baixados e preparados; a estrutura e as categorias consultadas ficam em cache no navegador para acelerar os próximos acessos. Na seleção por categoria, marque uma ou mais categorias e use **Incluir** ou **Excluir**; as regras ativas ficam visíveis ao lado. As opções de linhas e colunas zeradas, conferência de integridade, salvamento dos registros e tratamento de categorias sem descrição aparecem na mesma tela. “Juntar competências” reúne arquivos convertidos da mesma família e tipo, após conferir se possuem os mesmos campos.

O resultado abre em uma nova aba, que mostra o andamento enquanto a tabulação roda em segundo plano. Ao terminar, exibe colunas e rótulos mapeados, totais por linha e total geral, exportação CSV e opção para baixar o DBF dos registros selecionados. É possível escolher várias medidas se as colunas estiverem como “Não ativa”. A tabulação pode considerar o município escolhido na busca ou todos os municípios da UF.

Na tela de tabulação, use **Salvar combinação** para nomear e guardar linhas, colunas, medidas, filtros e opções do resultado. A área **Minhas Tabulações** aparece na navegação depois que um DBC é selecionado. Os modelos ficam disponíveis para outras competências do mesmo estado e tipo quando os campos e a definição oficial são compatíveis; a competência e o município escolhido não são gravados. As combinações ficam em `uploads/.cache/saved-tabulations.json` (ou dentro da pasta de dados da versão portátil) e acompanham a biblioteca local.

As tabulações leem apenas os campos selecionados no DBF e descartam os registros fora do município escolhido antes de decodificar os demais campos. A busca reutiliza por alguns minutos a lista anual do DATASUS por UF; a biblioteca guarda em `uploads/.cache/` os municípios, as listas de valores, os rótulos oficiais e os resultados recentes. Repetir a mesma configuração retorna o resultado do cache. Os arquivos DBF gerados pela opção “Salvar registros” ficam em `uploads/RESULTADOS/` e são entregues pela rota protegida de download.

## Fontes e organização

### SIGTAP e atualização das integrações

**Explorar SIGTAP** consulta a Tabela Unificada oficial por competência. Ao abrir a área, o TabulaSUS verifica o [diretório público do DATASUS](https://wiki.datasus.gov.br/sigtap/index.php/Download) no máximo a cada seis horas. Ao escolher uma competência, baixa o ZIP oficial uma vez, confere os layouts, o período, os registros, os relacionamentos e a integridade, e grava um banco local em `uploads/.cache/sigtap/`. Uma versão nova da mesma competência só substitui a anterior depois da validação. Se a fonte falhar, as competências já íntegras continuam disponíveis com a data da última carga. A atualização ocorre durante o uso, sem agendador externo. É necessário acesso de saída ao FTP oficial `ftp2.datasus.gov.br:21` para descobrir ou carregar dados ainda ausentes.

O explorador reúne pesquisa, filtros combináveis, filtros pesquisáveis em cada coluna da tabela, ficha de procedimentos, distribuições e comparação entre competências. Os filtros de coluna consultam todos os procedimentos do recorte, inclusive os que não estão na página visível. Os valores SA, SH e SP são referências da tabela, não produção, receita ou pagamento. Compatibilidade cadastral não garante autorização ou realização. Nos filtros SIGTAP das tabulações livres e prontas, o código do procedimento do DBC é comparado com o conjunto distinto de códigos da **mesma competência**. Um procedimento relacionado a diversos CBOs ou CIDs participa apenas uma vez de cada registro de produção. A conferência de códigos sem correspondência é feita sobre a base inteira e fica em cache; esses códigos são informados no resultado. Sem SIGTAP correspondente ao mês do arquivo, o cruzamento informa o erro e não usa silenciosamente uma tabela atual.

O FTP público distribui o ZIP sem transporte criptografado ou checksum autenticado. O TabulaSUS valida estrutura, competência, CRC do ZIP e integridade do banco importado, e registra um SHA-256 para reconhecer mudanças locais; essas verificações não provam a autenticidade criptográfica da publicação remota. Redes que bloqueiam FTP precisam liberar a porta 21 para carregar competências ainda não salvas neste computador.

As consultas CNES existentes continuam sob demanda. Classificação de gestão e natureza jurídica usa o cadastro da competência do relatório; se faltar, aparece sem classificação. Atendimento hospitalar SUS, vínculos profissionais e leitos consultados nos serviços atuais do CNES são identificados como dados atuais e renovados em cache a cada sete dias de uso. Um relatório já calculado que contenha dados atuais também expira em até sete dias. Assim, consultar uma competência histórica não transforma o cadastro atual em informação histórica.

O relatório **Hospitais de pequeno porte sem fins lucrativos** lê os arquivos mensais ST do CNES/DATASUS para as 27 UFs. Ele considera hospitais gerais (tipo 05) e especializados (tipo 07), soma os leitos existentes cirúrgicos, clínicos e complementares, e seleciona de 5 a 30 leitos inclusive. A natureza jurídica do grupo 3 do CNES (“entidades sem fins lucrativos”) é uma aproximação operacional de filantrópico; o recorte não confirma CEBAS ou outro certificado. A consulta só roda quando há arquivo publicado para todos os estados e o Distrito Federal. O nome da unidade vem do cadastro público atual do CNES; tipo, natureza jurídica e leitos são da competência mensal selecionada. A tabela permite buscar por nome, CNES ou município; filtrar por UF, município, tipo de hospital, natureza jurídica específica e faixa de leitos; ordenar e paginar os resultados. O CSV exporta todos os registros após os filtros aplicados.

### Vacinação (PNI) e release de dados

O relatório **Cobertura vacinal infantil** (PQA-VS, indicador 4) usa as doses aplicadas do PNI publicadas pelo Ministério da Saúde. Cada mês é um arquivo nacional de 1,4 a 4,3 GB, com todos os municípios misturados; por isso o TabulaSUS não lê esses arquivos no computador do usuário. O workflow `.github/workflows/pni-dados.yml` roda toda segunda-feira no GitHub Actions: confere quais meses mudaram na fonte, lê cada um inteiro sem gravar o CSV (`tools/pni/pni_totais.py`) e publica na release `pni-dados-AAAA` um ZIP por UF e mês, com um arquivo de totais por município, mais o manifesto do ano com origem, data e SHA-256. Essa release é marcada como pré-lançamento e o atualizador do programa a ignora.

No relatório, o TabulaSUS baixa o manifesto e, de cada ZIP, só o trecho do município escolhido, por pedidos HTTP de faixa de bytes, conferindo o CRC32 (`engine/pni_source.py`). Os nascidos vivos vêm do CSV anual do SINASC. Meses em que o SINASC preliminar ainda está incompleto mostram as doses, mas ficam sem cobertura. O workflow `pni-teste.yml` permite rodar um mês para um único município e baixar o resultado como SQLite.

- Dados originais: serviço HTTPS ou FTP público do DATASUS, separados em `uploads/{SIA|SIH}/{ano}/{mês}/{família}/`.
- Definições oficiais: `uploads/DEFINICOES/originais/TAB_{SIA|SIH}.zip`; arquivos DEF e referências ativas ficam em `uploads/DEFINICOES/{sistema}/`.
- DBFs convertidos: `uploads/CONVERTIDOS/{sistema}/{ano}/{mês}/{família}/`.
- Progresso temporário dos trabalhos: `uploads/.jobs/`.
- Cache local de valores de colunas e tabulações: `uploads/.cache/`.
- DBFs de registros selecionados para download: `uploads/RESULTADOS/`.
- Os arquivos DBC, DBF, ZIP, JSON e temporários em `uploads` ficam bloqueados para acesso HTTP direto.

## Requisitos

- Apache com uma versão do PHP ainda suportada pelo projeto PHP e `proc_open` habilitado (XAMPP).
- Python 3.10 ou superior para o mecanismo de dados. No XAMPP local, configure `TABWIN2_PYTHON` com o caminho completo de uma versão suportada. Para desenvolvimento sem alterar o ambiente global do Apache, use `uploads/.config/python-path.txt`; esse arquivo é local e não entra no Git. O pacote portátil usa o Python 3.14.8 que acompanha o TabulaSUS.
- Acesso de saída ao serviço HTTPS do DATASUS ou ao FTP público.

O mecanismo inclui o leitor DBF e o descompactador BLAST necessários para trabalhar sem instalar pacotes Python no ambiente do Apache. Os créditos e licenças dos componentes estão em `engine/vendor/`.

O empacotamento verifica o SHA-256 dos ZIPs oficiais do PHP e do Python antes de extrair, inclusive quando o arquivo já existe no cache de montagem. O Python embutido está fixado na versão 3.14.8 ([fonte oficial e checksum](https://www.python.org/downloads/release/python-3148/)): `a93abe456ab01bd96d7a085b3cdb6566b3063f4241360d114142fbdb07f0a310`. O PHP embutido é 8.5.11; seu checksum está no manifesto oficial de [releases Windows do PHP](https://www.php.net/~windows/releases/releases.json): `0ea96e0d2b9b737a6036f05cf4e95c49313faa6d0f27bd97edb2742503f0c043`. As URLs e os hashes esperados também ficam registrados em `packaging/build.ps1`. Os hashes dos executáveis BLAST incluídos no código estão em `engine/vendor/SOURCES.md`.

## Acesso local e rede

O TabulaSUS aceita por padrão apenas o acesso local por `localhost`, `127.0.0.1` ou `::1` nas portas locais padrão. Em uma instalação Apache com outro nome ou porta, configure `TABWIN2_ALLOWED_HOSTS` com as autoridades exatas permitidas; não use curingas. O inicializador portátil define automaticamente o host e a porta de loopback escolhidos.

As chamadas da interface usam sessão local e token CSRF. O fallback FTP permanece disponível para redes que bloqueiam HTTPS; para desativá-lo conscientemente, configure `TABWIN2_ALLOW_FTP_FALLBACK=0`. A interface informa quando um arquivo novo veio por HTTPS ou FTP, e o modo usado também fica registrado no manifesto local.
