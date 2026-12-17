(() => {
  'use strict';

  const $ = (id) => document.getElementById(id);
  const csrf = document.querySelector('meta[name="csrf-token"]')?.content || '';
  const yearSelect = $('reportYear');
  const monthSelect = $('reportMonth');
  const monthPicker = $('reportMonthPicker');
  const monthPickerTrigger = $('reportMonthTrigger');
  const monthPickerTriggerText = $('reportMonthTriggerText');
  const monthPickerMenu = $('reportMonthMenu');
  const monthPickerCount = $('reportMonthCount');
  const monthPickerOptions = $('reportMonthOptions');
  const ufSelect = $('reportUf');
  const municipalitySelect = $('reportMunicipality');
  const addFilterSelect = $('addReportFilter');
  const addedFilterRows = $('reportAdditionalFilters');
  const setupDialog = $('reportSetupDialog');
  const openButton = $('openReport');
  const availability = $('reportAvailability');
  const loader = $('reportLoader');
  const stage = $('reportStage');
  const detail = $('reportDetail');
  const progress = $('reportProgress');
  const progressFill = $('reportProgressFill');
  const progressLabel = $('reportProgressLabel');
  const downloadQueue = $('reportDownloadQueue');
  const downloadHeading = $('reportDownloadHeading');
  const downloadFiles = $('reportDownloadFiles');
  const downloadTasks = new Map();
  const notice = $('reportNotice');
  const empty = $('reportEmpty');
  const resultPanel = $('reportResult');
  const catalogPanel = $('predefinedCatalog');
  const workspacePanel = $('reportWorkspace');
  const localFiles = new Map();
  const results = new Map();
  const reportDefaults = new Map();
  const reportDefaultRequests = new Map();
  let allRows = [];
  let activeResult = null;
  let activeView = 'summary';
  let activeCnes = '';
  let activeAih = '';
  let activeOriginCode = '';
  let activeDestinationCode = '';
  let activeSimCauseCode = '';
  let activeYear = 0;
  let activeMonth = 0;
  let activeMonths = [];
  let reportMonths = [];
  let reportControlsReady = false;
  let filterRequest = 0;
  let competencyRequest = 0;
  let activeFilterTypes = [];
  let filterCategories = {};
  let columnFilters = new Map();
  let sortState = null;
  let columnFilterMenu = null;
  let tablePage = 1;
  let tablePageSize = 100;
  let pniFacilityFilterSelections = new Map();
  let pniFacilityFilterKey = '';
  const pniFacilityFilterDefinitions = [
    { id:'establishment', label:'Estabelecimento' },
    { id:'ageGroup', label:'Faixa etária', available:() => activeResult?.facilityAgeAvailable !== false },
    { id:'sex', label:'Sexo', available:() => activeResult?.facilitySexAvailable === true, unavailable:'Esta competência ainda não discrimina sexo.' },
    { id:'race', label:'Raça/cor', available:() => activeResult?.facilityRaceAvailable === true, unavailable:'Esta competência ainda não discrimina raça/cor.' },
    { id:'facilityNeighborhood', label:'Bairro da unidade' },
    { id:'vaccine', label:'Vacina' },
    { id:'doseName', label:'Dose' },
    { id:'strategyName', label:'Estratégia' },
    { id:'residenceOrigin', label:'Residência do usuário' },
    { id:'indicator4', label:'Esquema do indicador 4' }
  ];

  const monthNames = ['Janeiro', 'Fevereiro', 'Março', 'Abril', 'Maio', 'Junho', 'Julho', 'Agosto', 'Setembro', 'Outubro', 'Novembro', 'Dezembro'];
  const stateNames = { AC:'Acre', AL:'Alagoas', AP:'Amapá', AM:'Amazonas', BA:'Bahia', CE:'Ceará', DF:'Distrito Federal', ES:'Espírito Santo', GO:'Goiás', MA:'Maranhão', MT:'Mato Grosso', MS:'Mato Grosso do Sul', MG:'Minas Gerais', PA:'Pará', PB:'Paraíba', PR:'Paraná', PE:'Pernambuco', PI:'Piauí', RJ:'Rio de Janeiro', RN:'Rio Grande do Norte', RS:'Rio Grande do Sul', RO:'Rondônia', RR:'Roraima', SC:'Santa Catarina', SP:'São Paulo', SE:'Sergipe', TO:'Tocantins' };
  const stateCodes = { RO:'11', AC:'12', AM:'13', RR:'14', PA:'15', AP:'16', TO:'17', MA:'21', PI:'22', CE:'23', RN:'24', PB:'25', PE:'26', AL:'27', SE:'28', BA:'29', MG:'31', ES:'32', RJ:'33', SP:'35', PR:'41', SC:'42', RS:'43', MS:'50', MT:'51', GO:'52', DF:'53' };
  const siaFilterDefinitions = {
    manager: { label:'Gestor da produção', field:'managerCode', nameField:'managerName', allLabel:'Todos os gestores', responseKey:'managers', queryKey:'gestor', sourceLabel:'Arquivo DATASUS · SIA/PA' },
    legalNature: { label:'Natureza jurídica', field:'legalNatureCode', nameField:'legalNatureName', allLabel:'Todas as naturezas jurídicas', responseKey:'legalNatures', queryKey:'natureza', sourceLabel:'Arquivo DATASUS · SIA/PA' },
    managementType: { label:'Tipo de gestão', field:'managementTypeCode', nameField:'managementTypeName', allLabel:'Todos os tipos de gestão', responseKey:'managementTypes', queryKey:'tipo_gestao', sourceLabel:'Arquivo DATASUS · SIA/PA' },
    providerType: { label:'Tipo do prestador (público, privado etc.)', field:'providerTypeCode', nameField:'providerTypeName', allLabel:'Todos os tipos de prestador', responseKey:'providerTypes', queryKey:'tipo_prestador', sourceLabel:'Arquivo DATASUS · SIA/PA' },
    complexity: { label:'Complexidade do procedimento', field:'complexityCode', nameField:'complexityName', allLabel:'Todas as complexidades', responseKey:'complexities', queryKey:'complexidade', sourceLabel:'Arquivo DATASUS · SIA/PA' },
    financing: { label:'Financiamento (MAC/FAEC)', field:'financingCode', nameField:'financingName', allLabel:'Todos os financiamentos', responseKey:'financings', queryKey:'financiamento', sourceLabel:'Arquivo DATASUS · SIA/PA' }
  };
  const sihFilterDefinitions = {
    manager: { label:'Gestor da produção', field:'UF_ZI', nameField:'UF_ZIName', responseKey:'managers', queryKey:'gestor', sourceLabel:'Arquivo DATASUS · SIH (município gestor)' },
    financing: { label:'Financiamento (MAC/FAEC)', field:'FINANC', nameField:'FINANCName', responseKey:'financings', queryKey:'financiamento', sourceLabel:'Arquivo DATASUS · SIH' },
    faecType: { label:'Subtipo do FAEC', field:'FAEC_TP', nameField:'FAEC_TPName', responseKey:'faecTypes', queryKey:'faec', sourceLabel:'Arquivo DATASUS · SIH' },
    complexity: { label:'Complexidade', field:'COMPLEX', nameField:'COMPLEXName', responseKey:'complexities', queryKey:'complexidade', sourceLabel:'Arquivo DATASUS · SIH' },
    legalNature: { label:'Natureza jurídica', field:'NAT_JUR', nameField:'NAT_JURName', responseKey:'legalNatures', queryKey:'natureza', sourceLabel:'Arquivo DATASUS · SIH' },
    providerNature: { label:'Natureza do prestador', field:'NATUREZA', nameField:'NATUREZAName', responseKey:'providerNatures', queryKey:'natureza_prestador', sourceLabel:'Arquivo DATASUS · SIH' },
    management: { label:'Tipo de gestão', field:'GESTAO', nameField:'GESTAOName', responseKey:'managementTypes', queryKey:'gestao', sourceLabel:'Arquivo DATASUS · SIH' },
    admissionType: { label:'Caráter de atendimento', field:'CAR_INT', nameField:'CAR_INTName', responseKey:'admissionTypes', queryKey:'carater', sourceLabel:'Arquivo DATASUS · SIH' }
  };
  const sihSpFilterDefinitions = {
    manager: { label:'Gestor da produção', field:'SP_GESTOR', nameField:'SP_GESTORName', responseKey:'managers', queryKey:'gestor', sourceLabel:'Arquivo DATASUS · SIH/SP' },
    professionalCbo: { label:'CBO do profissional', field:'professionalCboCode', nameField:'professionalCboName', responseKey:'professionalCbos', queryKey:'cbo', sourceLabel:'Arquivo DATASUS · SIH/SP' },
    cnesManagement: { label:'Tipo de gestão · CNES', field:'cnesManagementCode', nameField:'cnesManagementName', responseKey:'cnesManagementTypes', queryKey:'cnes_gestao', sourceLabel:'CNES na competência · cadastro atual se ausente' },
    cnesNatureGroup: { label:'Natureza jurídica · grupo CNES', field:'cnesNatureGroupCode', nameField:'cnesNatureGroupName', responseKey:'cnesNatureGroups', queryKey:'cnes_grupo_natureza', sourceLabel:'CNES na competência · cadastro atual se ausente' },
    cnesLegalNature: { label:'Natureza jurídica detalhada · CNES', field:'cnesLegalNatureCode', nameField:'cnesLegalNatureName', responseKey:'cnesLegalNatures', queryKey:'cnes_natureza', sourceLabel:'CNES na competência · cadastro atual se ausente' },
    cnesHospitalSUS: { label:'Atendimento hospitalar SUS · CNES atual', field:'cnesHospitalSUSCode', nameField:'cnesHospitalSUSName', responseKey:'cnesHospitalSUS', queryKey:'cnes_atende_sus', sourceLabel:'Cadastro atual · pode diferir da competência histórica' }
  };
  const sinanFilterDefinitions = {
    cnesManagement:{ ...sihSpFilterDefinitions.cnesManagement, sourceLabel:'Cadastro atual do CNES' },
    cnesNatureGroup:{ ...sihSpFilterDefinitions.cnesNatureGroup, sourceLabel:'Cadastro atual do CNES' }
  };
  const sinascFilterDefinitions = {
    cnesManagement:{ ...sihSpFilterDefinitions.cnesManagement, label:'Gestão atual do estabelecimento · CNES', sourceLabel:'Cadastro atual do CNES' },
    residenceOrigin:{ label:'Origem da residência', field:'residenceOrigin', nameField:'residenceOriginName', queryKey:'origem_residencia', sourceLabel:'SINASC · município de residência', options:[['local','Mesmo município'],['outside','Outro município'],['unknown','Não informado']] },
    residenceMunicipality:{ label:'Município de residência na UF', field:'residenceMunicipality', nameField:'residenceMunicipalityName', queryKey:'municipio_residencia', sourceLabel:'SINASC · município de residência', searchable:true },
    delivery:{ label:'Tipo de parto', field:'deliveryType', nameField:'deliveryTypeName', queryKey:'parto', sourceLabel:'SINASC · PARTO', options:[['1','Vaginal'],['2','Cesárea'],['unknown','Não informado']] },
    prenatalBand:{ label:'Consultas de pré-natal', field:'prenatalBand', nameField:'prenatalBandName', queryKey:'prenatal', sourceLabel:'SINASC · CONSPRENAT / CONSULTAS', options:[['0','Nenhuma'],['1-3','1 a 3'],['4-6','4 a 6'],['7+','7 ou mais'],['unknown','Não informado']] },
    prenatalStart:{ label:'Início do pré-natal', field:'prenatalStartBand', nameField:'prenatalStartBandName', queryKey:'inicio_prenatal', sourceLabel:'SINASC · MESPRENAT', options:[['1-3','1º ao 3º mês'],['4-6','4º ao 6º mês'],['7-9','7º ao 9º mês'],['unknown','Não informado']] },
    gestation:{ label:'Semanas de gestação', field:'gestationBand', nameField:'gestationBandName', queryKey:'gestacao', sourceLabel:'SINASC · SEMAGESTAC / GESTACAO', options:[['under22','Menos de 22 semanas'],['22-27','22 a 27'],['28-31','28 a 31'],['32-36','32 a 36'],['37-41','37 a 41'],['42+','42 ou mais'],['unknown','Não informado']] },
    weight:{ label:'Peso ao nascer', field:'weightBand', nameField:'weightBandName', queryKey:'peso', sourceLabel:'SINASC · PESO', options:[['under1500','Menos de 1.500 g'],['1500-2499','1.500 a 2.499 g'],['2500+','2.500 g ou mais'],['unknown','Não informado']] },
    maternalAge:{ label:'Idade da mãe', field:'maternalAgeBand', nameField:'maternalAgeBandName', queryKey:'idade_mae', sourceLabel:'SINASC · IDADEMAE', options:[['under20','Menos de 20 anos'],['20-34','20 a 34 anos'],['35+','35 anos ou mais'],['unknown','Não informado']] },
    maternalEducation:{ label:'Escolaridade da mãe', field:'maternalEducation', nameField:'maternalEducationName', queryKey:'escolaridade_mae', sourceLabel:'SINASC · ESCMAE2010', options:[['0','Sem escolaridade'],['1','Fundamental I'],['2','Fundamental II'],['3','Ensino médio'],['4','Superior incompleto'],['5','Superior completo'],['unknown','Não informado']] },
    maternalRace:{ label:'Raça/cor da mãe', field:'maternalRace', nameField:'maternalRaceName', queryKey:'raca_mae', sourceLabel:'SINASC · RACACORMAE', options:[['1','Branca'],['2','Preta'],['3','Amarela'],['4','Parda'],['5','Indígena'],['unknown','Não informado']] },
    apgar1:{ label:'Apgar no 1º minuto', field:'apgar1Band', nameField:'apgar1BandName', queryKey:'apgar1', sourceLabel:'SINASC · APGAR1', options:[['0-3','0 a 3'],['4-6','4 a 6'],['7-10','7 a 10'],['unknown','Não informado']] },
    apgar5:{ label:'Apgar no 5º minuto', field:'apgar5Band', nameField:'apgar5BandName', queryKey:'apgar5', sourceLabel:'SINASC · APGAR5', options:[['0-3','0 a 3'],['4-6','4 a 6'],['7-10','7 a 10'],['unknown','Não informado']] },
    anomaly:{ label:'Anomalia congênita registrada', field:'anomalyStatus', nameField:'anomalyStatusName', queryKey:'anomalia', sourceLabel:'SINASC · IDANOMAL', options:[['1','Sim'],['2','Não'],['unknown','Não informado']] }
  };
  const simMortalityFilterDefinitions = {
    cnesManagement:{ label:'Gestão do estabelecimento de ocorrência', field:'cnesManagementCode', nameField:'cnesManagementName', queryKey:'cnes_gestao', sourceLabel:'CNES na competência · cadastro atual se ausente', options:[['MUNICIPAL','Gestão municipal'],['ESTADUAL','Gestão estadual'],['DUPLA','Dupla gestão'],['NAO_INFORMADA','Gestão não informada']] },
    residenceOrigin:{ label:'Residência no município do óbito ou em outro', field:'residenceOrigin', nameField:'residenceOriginName', queryKey:'origem_residencia', sourceLabel:'SIM · CODMUNRES', options:[['local','Residente no município de ocorrência'],['outside','Residente em outro município'],['unknown','Residência não informada']] },
    residenceMunicipality:{ label:'Município de residência', field:'residenceMunicipality', nameField:'residenceMunicipalityName', queryKey:'municipio_residencia', sourceLabel:'SIM · CODMUNRES / IBGE', searchable:true },
    naturalityMunicipality:{ label:'Município de nascimento', field:'naturalityMunicipality', nameField:'naturalityMunicipalityName', queryKey:'municipio_nascimento', sourceLabel:'SIM · CODMUNNATU / IBGE', searchable:true, searchPlaceholder:'Buscar município de nascimento…' },
    ageGroup:{ label:'Faixa etária', field:'ageGroup', nameField:'ageGroupName', queryKey:'faixa_etaria', sourceLabel:'SIM · IDADE', options:[['under1','Menor de 1 ano'],['1-17','1 a 17 anos'],['18-29','18 a 29 anos'],['30-59','30 a 59 anos'],['60+','60 anos ou mais'],['unknown','Não informado']] },
    sex:{ label:'Sexo', field:'sex', nameField:'sexName', queryKey:'sexo', sourceLabel:'SIM · SEXO', options:[['1','Masculino'],['2','Feminino'],['unknown','Ignorado / não informado']] },
    race:{ label:'Raça/cor', field:'race', nameField:'raceName', queryKey:'raca_cor', sourceLabel:'SIM · RACACOR', options:[['1','Branca'],['2','Preta'],['3','Amarela'],['4','Parda'],['5','Indígena'],['unknown','Ignorada / não informada']] },
    education:{ label:'Escolaridade', field:'education', nameField:'educationName', queryKey:'escolaridade', sourceLabel:'SIM · ESC2010', options:[['0','Sem escolaridade'],['1','Fundamental I'],['2','Fundamental II'],['3','Ensino médio'],['4','Superior incompleto'],['5','Superior completo'],['unknown','Ignorada / não informada']] },
    maritalStatus:{ label:'Situação conjugal', field:'maritalStatus', nameField:'maritalStatusName', queryKey:'situacao_conjugal', sourceLabel:'SIM · ESTCIV', options:[['1','Solteiro(a)'],['2','Casado(a)'],['3','Viúvo(a)'],['4','Separado(a) / divorciado(a)'],['5','União estável'],['unknown','Ignorada / não informada']] },
    deathPlace:{ label:'Local de ocorrência do óbito', field:'deathPlace', nameField:'deathPlaceName', queryKey:'local_obito', sourceLabel:'SIM · LOCOCOR', options:[['1','Hospital'],['2','Outro estabelecimento de saúde'],['3','Domicílio'],['4','Via pública'],['5','Outro local'],['6','Aldeia indígena'],['unknown','Ignorado / não informado']] },
    medicalAssistance:{ label:'Assistência médica durante a doença', field:'medicalAssistance', nameField:'medicalAssistanceName', queryKey:'assistencia_medica', sourceLabel:'SIM · ASSISTMED', options:[['1','Sim'],['2','Não'],['unknown','Ignorada / não informada']] },
    necropsy:{ label:'Necropsia', field:'necropsy', nameField:'necropsyName', queryKey:'necropsia', sourceLabel:'SIM · NECROPSIA', options:[['1','Sim'],['2','Não'],['unknown','Ignorada / não informada']] },
    certifier:{ label:'Tipo de atestante', field:'certifier', nameField:'certifierName', queryKey:'atestante', sourceLabel:'SIM · ATESTANTE', options:[['1','Médico assistente'],['2','Médico substituto'],['3','IML'],['4','SVO'],['5','Outro médico'],['unknown','Ignorado / não informado']] }
  };
  const simInfantMortalityFilterDefinitions = {
    cnesManagement:{ label:'Gestão do estabelecimento de ocorrência', field:'cnesManagementCode', nameField:'cnesManagementName', queryKey:'cnes_gestao', sourceLabel:'CNES na competência · cadastro atual se ausente', options:[['MUNICIPAL','Gestão municipal'],['ESTADUAL','Gestão estadual'],['DUPLA','Dupla gestão'],['NAO_INFORMADA','Gestão não informada']] },
    ageBand:{ label:'Faixa etária do óbito', field:'ageBand', nameField:'ageBandName', queryKey:'faixa_etaria', sourceLabel:'SIM · diferença entre nascimento e óbito', options:[['early','0 a 6 dias'],['late','7 a 27 dias'],['post','28 a 364 dias']] },
    sex:{ label:'Sexo da criança', field:'sex', nameField:'sexName', queryKey:'sexo', sourceLabel:'SIM · SEXO', options:[['male','Masculino'],['female','Feminino'],['unknown','Ignorado / não informado']] },
    race:{ label:'Raça/cor da criança', field:'race', nameField:'raceName', queryKey:'raca_cor', sourceLabel:'SIM · RACACOR', options:[['1','Branca'],['2','Preta'],['3','Amarela'],['4','Parda'],['5','Indígena'],['unknown','Ignorada / não informada']] },
    causeGroup:{ label:'Causa básica · CID-10', field:'causeGroup', nameField:'causeGroupName', queryKey:'causa_basica', sourceLabel:'SIM · CAUSABAS / CID-10', responseKey:'simCauses', searchable:true, searchPlaceholder:'Buscar código ou causa básica…' },
    birthWeightBand:{ label:'Peso ao nascer', field:'birthWeightBand', nameField:'birthWeightBandName', queryKey:'peso_nascimento', sourceLabel:'SIM · PESO', options:[['under1500','Menos de 1.500 g'],['1500-2499','1.500 a 2.499 g'],['2500+','2.500 g ou mais'],['unknown','Não informado']] },
    gestationBand:{ label:'Semanas de gestação', field:'gestationBand', nameField:'gestationBandName', queryKey:'semanas_gestacao', sourceLabel:'SIM · SEMAGESTAC', options:[['under28','Menos de 28 semanas'],['28-31','28 a 31 semanas'],['32-36','32 a 36 semanas'],['37-41','37 a 41 semanas'],['42+','42 semanas ou mais'],['unknown','Não informado']] },
    maternalAgeBand:{ label:'Idade da mãe', field:'maternalAgeBand', nameField:'maternalAgeBandName', queryKey:'idade_mae', sourceLabel:'SIM · IDADEMAE', options:[['under20','Menos de 20 anos'],['20-34','20 a 34 anos'],['35+','35 anos ou mais'],['unknown','Não informada']] },
    delivery:{ label:'Tipo de parto', field:'delivery', nameField:'deliveryName', queryKey:'parto', sourceLabel:'SIM · PARTO', options:[['1','Vaginal'],['2','Cesáreo'],['unknown','Não informado']] },
    deathPlace:{ label:'Local de ocorrência do óbito', field:'deathPlace', nameField:'deathPlaceName', queryKey:'local_obito', sourceLabel:'SIM · LOCOCOR', options:[['1','Hospital'],['2','Outro estabelecimento de saúde'],['3','Domicílio'],['4','Via pública'],['5','Outro local'],['6','Aldeia indígena'],['unknown','Ignorado / não informado']] },
    medicalCare:{ label:'Assistência médica', field:'medicalCare', nameField:'medicalCareName', queryKey:'assistencia_medica', sourceLabel:'SIM · ASSISTMED', options:[['1','Sim'],['2','Não'],['unknown','Ignorada / não informada']] },
    occurrenceMunicipality:{ label:'Município de ocorrência do óbito', field:'occurrenceMunicipality', nameField:'occurrenceMunicipalityName', queryKey:'municipio_obito', sourceLabel:'SIM · CODMUNOCOR / IBGE', searchable:true, searchPlaceholder:'Buscar município do óbito…' }
  };
  const sihOccupancyFilterDefinitions = {
    ...sihFilterDefinitions,
    specialty: { label:'Especialidade do leito', field:'ESPEC', nameField:'ESPECName', responseKey:'specialties', queryKey:'especialidade' }
  };
  const reportConfigurations = {
    'sia-pa-producao': {
      id:'sia-pa-producao', system:'sia', systemCode:'SIA', kind:'PA', systemLabel:'SIA/SUS', sourceLabel:'produção ambulatorial',
      workspaceTitle:'Produção Ambulatorial · SIA/SUS', introLabel:'PRODUÇÃO AMBULATORIAL · SIA/SUS', introTitle:'Produção ambulatorial por estabelecimento.',
      introDescription:'Produção ambulatorial por competência, com detalhamento por procedimento SIGTAP.',
      setupTitle:'Produção ambulatorial por estabelecimento', setupDescription:'Escolha a origem e a competência. Vários meses exigem bases já baixadas. Os filtros adicionais são opcionais.',
      emptyMessage:'Escolha a UF e a competência. Município, gestão, tipo de prestador, natureza jurídica, complexidade e financiamento são opcionais.',
      municipalityLabel:'MUNICÍPIO',
      filterNote:'O município e os demais filtros valem para toda a consulta. Use Ctrl no Windows ou Command no Mac para marcar várias categorias no mesmo filtro. Sem seleção, todas são consideradas; filtros diferentes são combinados.',
      methodTitle:'Como ler glosas e rejeições:', methodText:' glosas são a diferença positiva entre o apresentado e o aprovado. A base ambulatorial não traz um total independente de rejeições; esse indicador conta linhas apresentadas com quantidade aprovada igual a zero.',
      detailPrefix:'Procedimentos SIGTAP', countMetric:'qtd_aprovada', countLabel:'QUANTIDADE APROVADA', valueMetric:'valor_aprovado', valueLabel:'VALOR APROVADO',
      summaryTitle:'Produção por estabelecimento', detailTitlePrefix:'Procedimentos SIGTAP', detailCountLabel:'COMPOSIÇÕES SIGTAP',
      filters:siaFilterDefinitions, tableSearchSummary:'Buscar estabelecimento ou CNES', tableSearchDetail:'Buscar código SIGTAP ou procedimento'
    },
    'sia-pa-procedimentos': {
      id:'sia-pa-procedimentos', system:'sia', systemCode:'SIA', kind:'PA', systemLabel:'SIA/SUS', sourceLabel:'produção ambulatorial por procedimento',
      workspaceTitle:'Procedimentos ambulatoriais · SIA/SUS', introLabel:'PRODUÇÃO AMBULATORIAL · SIGTAP', introTitle:'Produção ambulatorial por procedimento.',
      introDescription:'Quantidades e valores apresentados e aprovados por procedimento, com classificação SIGTAP e abertura dos estabelecimentos produtores.',
      setupTitle:'Produção por procedimento', setupDescription:'Escolha a UF e as competências da produção ambulatorial. Município e filtros oficiais são opcionais.',
      emptyMessage:'Escolha a UF e a competência. Município, gestor, natureza jurídica, complexidade e financiamento são opcionais.',
      municipalityLabel:'MUNICÍPIO',
      filterNote:'Grupo, subgrupo e financiamento SIGTAP descrevem a referência oficial da competência. O financiamento registrado vem dos dados da produção SIA. Os filtros adicionais valem para toda a consulta.',
      methodTitle:'Como interpretar as diferenças:', methodText:' as diferenças entre apresentado e aprovado são comparações dos campos da base PA e não devem ser tratadas automaticamente como glosa oficial. A produção é agrupada por código SIGTAP; o detalhamento mostra as unidades que registraram o procedimento.',
      countMetric:'qtd_aprovada', countLabel:'QUANTIDADE APROVADA', valueMetric:'valor_aprovado', valueLabel:'VALOR APROVADO',
      summaryTitle:'Produção ambulatorial por procedimento', detailTitlePrefix:'Estabelecimentos · procedimento SIGTAP', detailCountLabel:'ESTABELECIMENTOS NO RECORTE', summaryCountLabel:'PROCEDIMENTOS NO RECORTE', summaryCountUniqueField:'code', detailCountUniqueField:'code',
      itemLabel:'procedimentos', detailItemLabel:'estabelecimentos',
      filters:siaFilterDefinitions, tableSearchSummary:'Buscar procedimento ou código SIGTAP', tableSearchDetail:'Buscar estabelecimento ou CNES'
    },
    'sih-rd-producao': {
      id:'sih-rd-producao', system:'sih', systemCode:'SIH', kind:'RD', systemLabel:'SIH/SUS', sourceLabel:'produção hospitalar',
      workspaceTitle:'Produção Hospitalar · SIH/SUS', introLabel:'PRODUÇÃO HOSPITALAR · SIH/SUS', introTitle:'Produção hospitalar por estabelecimento.',
      introDescription:'AIHs e valores por hospital, com detalhamento do procedimento principal, complexidade e financiamento.',
      setupTitle:'Produção hospitalar por estabelecimento', setupDescription:'Escolha a UF e a competência das AIHs. Vários meses exigem bases já baixadas. Município e filtros adicionais são opcionais.',
      emptyMessage:'Escolha a UF e a competência. Município da internação, gestor da produção, financiamento (MAC/FAEC), subtipo FAEC, complexidade, natureza jurídica, natureza do prestador, gestão e caráter de atendimento são opcionais.',
      municipalityLabel:'MUNICÍPIO DA INTERNAÇÃO',
      filterNote:'O município selecionado representa o local da internação. Gestor da produção usa o Município Gestor oficial (UF_ZI) das AIHs. Use Ctrl no Windows ou Command no Mac para marcar várias categorias no mesmo filtro. Sem seleção, todas são consideradas; filtros diferentes são combinados.',
      methodTitle:'Como ler os dados hospitalares:', methodText:' o relatório usa AIHs processadas no SIH/RD. Renovações de longa permanência podem aparecer em competências sucessivas; rejeições RJ/ER não entram nesta soma.',
      detailPrefix:'Procedimento principal', countMetric:'qtd_aih', countLabel:'AIHs PROCESSADAS', valueMetric:'valor_total', valueLabel:'VALOR TOTAL DAS AIHs',
      summaryTitle:'Produção hospitalar por estabelecimento', detailTitlePrefix:'Composição da AIH', detailCountLabel:'COMBINAÇÕES DE PROCEDIMENTO',
      filters:sihFilterDefinitions, tableSearchSummary:'Buscar hospital ou CNES', tableSearchDetail:'Buscar código SIGTAP ou procedimento'
    },
    'sih-rd-rejeicoes': {
      id:'sih-rd-rejeicoes', system:'sih', systemCode:'SIH', kind:'RJ', requiredKinds:['RJ'], optionalKinds:['ER'], systemLabel:'SIH/SUS', sourceLabel:'AIHs rejeitadas',
      workspaceTitle:'AIHs rejeitadas · SIH/SUS', introLabel:'REJEIÇÕES HOSPITALARES · SIH/SUS', introTitle:'AIHs rejeitadas por estabelecimento.',
      introDescription:'Quantidade e valores associados às AIHs rejeitadas, com os motivos registrados no processamento.',
      setupTitle:'AIHs rejeitadas por estabelecimento', setupDescription:'Escolha a competência. Vários meses exigem bases já baixadas. Os filtros são opcionais.',
      emptyMessage:'Escolha a UF e a competência. Município da internação, gestor da produção, financiamento (MAC/FAEC), subtipo FAEC, complexidade, natureza jurídica, natureza do prestador, gestão e caráter de atendimento são opcionais.',
      municipalityLabel:'MUNICÍPIO DA INTERNAÇÃO',
      filterNote:'O município selecionado representa o local da internação. Gestor da produção usa o Município Gestor oficial (UF_ZI) das AIHs rejeitadas. Use Ctrl no Windows ou Command no Mac para marcar várias categorias no mesmo filtro. Sem seleção, todas são consideradas; filtros diferentes são combinados.',
      methodTitle:'Como interpretar os valores:', methodText:' o relatório usa os valores registrados na própria base SIH/RJ. Os motivos vêm do SIH/ER e uma AIH pode ter mais de uma crítica, sem duplicar seus valores.',
      detailPrefix:'Composição da AIH', countMetric:'qtd_aih_rejeitada', countLabel:'AIHs REJEITADAS', valueMetric:'valor_rejeitado', valueLabel:'VALOR REJEITADO',
      summaryTitle:'AIHs rejeitadas por estabelecimento', detailTitlePrefix:'AIHs rejeitadas · composição e críticas', detailCountLabel:'COMBINAÇÕES DE PROCEDIMENTO',
      filters:sihFilterDefinitions, tableSearchSummary:'Buscar hospital ou CNES', tableSearchDetail:'Buscar procedimento ou motivo da rejeição'
    },
    'sih-rd-ocupacao': {
      id:'sih-rd-ocupacao', system:'sih', systemCode:'SIH', kind:'RD', requiredKinds:['RD','RJ'], optionalKinds:['ER'], kindsByView:{services:['SP']},
      systemLabel:'SIH/SUS · CNES', sourceLabel:'ocupação de leitos', tableMode:'occupancy', defaultMunicipalityCode:'150140',
      workspaceTitle:'Ocupação de leitos · SIH/SUS', introLabel:'OCUPAÇÃO DE LEITOS · SIH/SUS', introTitle:'Ocupação de leitos hospitalares.',
      introDescription:'Internações, diárias, rejeições e capacidade SUS por estabelecimento, com ligação às AIHs e aos serviços profissionais.',
      setupTitle:'Ocupação de leitos por estabelecimento', setupDescription:'Escolha a UF e a competência. Vários meses exigem bases já baixadas. Município e filtros adicionais são opcionais.',
      emptyMessage:'Escolha a UF e a competência. Município, gestor da produção, especialidade, financiamento, complexidade, natureza jurídica e demais filtros são opcionais.',
      municipalityLabel:'MUNICÍPIO DA INTERNAÇÃO',
      filterNote:'Os filtros selecionados são aplicados às AIHs processadas e rejeitadas. Gestor da produção usa o Município Gestor oficial (UF_ZI). Use Ctrl no Windows ou Command no Mac para marcar várias categorias no mesmo filtro. Sem seleção, todas são consideradas; filtros diferentes são combinados.',
      methodTitle:'Como interpretar a ocupação:', methodText:' as diárias registradas vêm das AIHs processadas no SIH/RD. As rejeições entram apenas no saldo potencial, sem serem tratadas como internações confirmadas. A quantidade de leitos vem da consulta atual ao CNES e pode não corresponder exatamente à competência histórica.',
      countMetric:'aihCount', countLabel:'AIHs PROCESSADAS', valueMetric:'dailyCount', valueLabel:'DIÁRIAS SIH',
      summaryTitle:'Ocupação por estabelecimento', detailTitlePrefix:'AIHs e permanência', detailCountLabel:'AIHs DA UNIDADE',
      filters:sihOccupancyFilterDefinitions, tableSearchSummary:'Buscar hospital ou CNES', tableSearchDetail:'Buscar AIH, procedimento ou motivo'
    },
    'sih-sp-profissionais': {
      id:'sih-sp-profissionais', system:'sih', systemCode:'SIH', kind:'SP', systemLabel:'SIH/SUS · SP', sourceLabel:'serviços profissionais',
      tableMode:'flat', defaultMunicipalityCode:'150140',
      workspaceTitle:'Serviços Profissionais · SIH/SUS', introLabel:'SERVIÇOS PROFISSIONAIS · SIH/SUS', introTitle:'Produção profissional por AIH.',
      introDescription:'Atos e valores profissionais por autorização, procedimento, estabelecimento e profissional executor.',
      setupTitle:'Serviços profissionais por AIH', setupDescription:'Escolha a UF e a competência. Vários meses exigem bases já baixadas. O recorte inicial segue o estado escolhido no mapa.',
      emptyMessage:'Escolha a UF e a competência. Município, gestor da produção, CBO, tipo de gestão, natureza jurídica e atendimento hospitalar SUS são opcionais.',
      municipalityLabel:'MUNICÍPIO DE ATENDIMENTO',
      filterNote:'O município representa o local de atendimento. Gestor e CBO vêm do SIH/SP. Como o SP não traz tipo de gestão nem natureza jurídica, esses filtros usam o CNES da mesma competência e recorrem ao cadastro atual quando não há registro histórico. O atendimento hospitalar SUS usa o cadastro atual.',
      methodTitle:'Como ler os valores profissionais:', methodText:' são somados os valores SP e seus complementos federais e locais. A quantidade de atos é contada uma vez por AIH, procedimento e CNS, mesmo quando há mais de um tipo de valor na base.',
      countMetric:'acts', countLabel:'ATOS REGISTRADOS', valueMetric:'value', valueLabel:'VALOR DOS SERVIÇOS',
      summaryTitle:'Serviços profissionais por AIH', detailTitlePrefix:'Serviços profissionais', detailCountLabel:'LANÇAMENTOS PROFISSIONAIS',
      filters:sihSpFilterDefinitions, tableSearchSummary:'Buscar AIH, hospital, procedimento, CNS ou profissional', tableSearchDetail:'Buscar CNS ou procedimento'
    },
    'sih-rd-fluxo': {
      id:'sih-rd-fluxo', system:'sih', systemCode:'SIH', kind:'RD', systemLabel:'SIH/SUS', sourceLabel:'fluxo de internações',
      tableMode:'flat', countMetric:'aihCount', countLabel:'AIHs processadas', valueMetric:'totalValue', valueLabel:'VALOR TOTAL DAS AIHs',
      workspaceTitle:'Fluxo de internações · SIH/SUS', introLabel:'FLUXO DE INTERNAÇÕES · SIH/SUS', introTitle:'Origem e destino das internações.',
      introDescription:'Cruze o município de residência com o hospital e o município onde a internação foi registrada.',
      setupTitle:'Fluxo de internações por origem e destino', setupDescription:'Escolha a UF, o município de internação e a competência. Os filtros adicionais são opcionais.',
      emptyMessage:'Escolha a UF e a competência. O município de internação, o gestor da produção, o financiamento, a complexidade e os demais filtros são opcionais.',
      municipalityLabel:'MUNICÍPIO DE INTERNAÇÃO · DESTINO',
      filterNote:'A origem vem do município de residência (MUNIC_RES) e o destino do município da internação (MUNIC_MOV), ambos no SIH/RD. O hospital vem do CNES informado no arquivo. Filtros adicionais são aplicados às AIHs processadas; use Ctrl ou Command para selecionar várias categorias.',
      methodTitle:'Como interpretar o fluxo:', methodText:' a tabela conta AIHs processadas e não pessoas únicas. Uma mesma pessoa pode gerar mais de uma AIH; em consultas com várias competências, internações prolongadas também podem aparecer em meses diferentes. AIHs rejeitadas não são tratadas como internações confirmadas.',
      summaryTitle:'Fluxo de internações por origem e destino', tableSearchSummary:'Buscar município de origem, hospital ou destino', tableSearchDetail:'Buscar AIH, procedimento ou saída',
      filters:sihFilterDefinitions
    },
    'sinan-dengue': {
      id:'sinan-dengue', system:'sinan', systemCode:'SINAN', kind:'DENGUE', remoteSource:true, tableMode:'flat',
      systemLabel:'SINAN · VIGILÂNCIA', sourceLabel:'notificações públicas do SINAN', defaultUf:'PA', defaultMunicipalityCode:'150140',
      workspaceTitle:'Dengue · SINAN', introLabel:'VIGILÂNCIA EPIDEMIOLÓGICA · SINAN', introTitle:'Notificações de dengue.',
      introDescription:'Consulte em uma tabela as semanas epidemiológicas, unidades notificadoras e municípios de residência.',
      setupTitle:'Notificações de dengue', setupDescription:'Escolha o estado, o município das unidades notificadoras e o período. Se quiser, filtre por gestão ou natureza jurídica do CNES.',
      emptyMessage:'O relatório considera as unidades notificadoras cadastradas no município escolhido. Escolha ao menos um mês; os filtros de gestão e natureza jurídica são opcionais.', missingMunicipalityMessage:'Selecione o município das unidades notificadoras.',
      municipalityLabel:'MUNICÍPIO DAS UNIDADES',
      filterNote:'Gestão municipal, estadual ou dupla e natureza pública, privada ou sem fins lucrativos vêm do cadastro atual do CNES. Selecione várias opções com Ctrl no Windows ou Command no Mac. Os filtros são opcionais e podem ser combinados.',
      methodTitle:'Como interpretar este relatório:', methodText:' cada linha combina semana epidemiológica, unidade notificadora e município de residência. Os totais são notificações, não pessoas únicas, e as semanas recentes podem ser revistas.',
      summaryTitle:'Notificações de dengue', countMetric:'notifications', countLabel:'NOTIFICAÇÕES',
      tableSearchSummary:'Buscar semana epidemiológica', tableSearchDetail:'Buscar unidade, CNES ou município de residência', filters:sinanFilterDefinitions
    }
  };
  for (const [id, name, kind] of [['sinan-chikungunya','Chikungunya','CHIK'],['sinan-zika','Zika','ZIKA']]) {
    reportConfigurations[id] = {
      ...reportConfigurations['sinan-dengue'], id, kind, firstYear:kind === 'CHIK' ? 2014 : 2015,
      workspaceTitle:`${name} · SINAN`, introTitle:`Notificações de ${name}.`,
      introDescription:`Consulte em uma tabela as semanas epidemiológicas, unidades notificadoras e municípios de residência.`,
      setupTitle:`Notificações de ${name}`, summaryTitle:`Notificações de ${name}`,
      methodText:` os totais representam notificações de ${name}, não pessoas únicas. Prováveis excluem as descartadas; confirmadas seguem a classificação final própria do agravo. ${kind === 'CHIK' ? 'Internações registradas incluem notificações ainda não confirmadas.' : 'Gestantes notificadas incluem casos ainda não confirmados.'} Cada linha mostra semana, unidade e residência.`,
    };
  }
  const sinanWorkhealthAgravoCodes = new Set(['ACGR','ACBI','CANC','DERM','PAIR','PNEU','MENT','LERD','IEXO']);
  reportConfigurations['sinan-saude-trabalhador'] = {
    id:'sinan-saude-trabalhador', system:'sinan', systemCode:'SINAN', kind:'TRABALHO', remoteSource:true, tableMode:'flat', monthlyDetail:true,
    firstYear:2007, defaultUf:'PA', filters:{}, fileLabel:'SINAN · bases oficiais', loaderDetail:'agravos relacionados ao trabalho',
    systemLabel:'SINAN · SAÚDE DO TRABALHADOR', sourceLabel:'agravos relacionados ao trabalho',
    workspaceTitle:'Saúde do trabalhador · SINAN', introLabel:'VIGILÂNCIA EM SAÚDE DO TRABALHADOR · SINAN',
    introTitle:'Agravos relacionados ao trabalho.',
    introDescription:'Consulte notificações de acidentes e doenças relacionadas ao trabalho, com detalhamento dos campos disponíveis em cada agravo.',
    setupTitle:'Agravos relacionados ao trabalho',
    setupDescription:'Escolha o município notificante, o ano e os meses. A consulta reúne nove agravos: acidentes, doenças ocupacionais, LER/DORT e intoxicação exógena relacionada ao trabalho.',
    emptyMessage:'Escolha o município notificante e ao menos um mês para consultar os nove agravos relacionados ao trabalho.',
    missingMunicipalityMessage:'Selecione o município onde as notificações foram registradas.',
    municipalityLabel:'MUNICÍPIO NOTIFICANTE', monthLabel:'MÊS DA NOTIFICAÇÃO', competenceLabel:'MÊS DA NOTIFICAÇÃO',
    monthHelp:'O mês considera a data de notificação para comparar os agravos no mesmo critério.',
    availabilityText:'Consulta municipal · bases oficiais do SINAN · detalhamento conforme os campos de cada agravo.',
    filterNote:'A tabela reúne nove agravos em linhas separadas. O detalhamento permite explorar sexo, idade, raça/cor, residência, ocupação, atividade econômica e campos específicos de cada ficha. Em intoxicação exógena, entram apenas notificações com exposição decorrente do trabalho marcada como Sim.',
    methodTitle:'Como interpretar:',
    methodText:' cada total representa notificações registradas no SINAN, não pessoas únicas. O mês usa a data de notificação para permitir comparação entre agravos; campos ausentes em uma versão não são convertidos em zero nem inventados. Intoxicações só são classificadas como ocupacionais quando DOENCA_TRA = Sim, conforme a ficha do SINAN.',
    summaryTitle:'Notificações por agravo relacionado ao trabalho', detailTitlePrefix:'Detalhamento do agravo',
    itemLabel:'agravos relacionados ao trabalho', detailItemLabel:'combinações de respostas',
    backLabel:'← Agravos', tableSearchSummary:'Buscar agravo', tableSearchDetail:'Buscar em qualquer coluna'
  };
  reportConfigurations['sim-mortalidade'] = {
    ...reportConfigurations['sinan-dengue'], id:'sim-mortalidade', system:'sim', systemCode:'SIM', kind:'MORTALIDADE', filters:simMortalityFilterDefinitions,
    systemLabel:'SIM · MORTALIDADE', sourceLabel:'declarações públicas do SIM', workspaceTitle:'Mortalidade · SIM',
    introLabel:'MORTALIDADE · SIM', introTitle:'Mortalidade por semana e causa.',
    introDescription:'Consulte os óbitos por causa básica, residência e características disponíveis na Declaração de Óbito.',
    setupTitle:'Mortalidade', setupDescription:'Escolha o estado, o município de ocorrência e o período para consultar os óbitos.',
    emptyMessage:'Escolha ao menos um mês para consultar a base pública do SIM.', municipalityLabel:'MUNICÍPIO DE OCORRÊNCIA', missingMunicipalityMessage:'Selecione o município de ocorrência dos óbitos.',
    filterNote:'O município escolhido é o de ocorrência do óbito. “Local do óbito” indica a categoria do lugar; “estabelecimento de ocorrência” identifica a unidade CNES registrada na declaração. Adicione filtros opcionais para residência, nascimento, faixa etária, sexo, raça/cor, escolaridade e outros campos. Use Ctrl ou Command para selecionar várias categorias no mesmo filtro.',
    methodTitle:'Como interpretar este relatório:', methodText:' os totais são declarações de óbito não fetal do SIM. O recorte usa o município escolhido como local de ocorrência; a residência pode ser filtrada por município. O detalhamento apresenta contagens agrupadas, sem nomes ou identificadores pessoais.',
    summaryTitle:'Óbitos por semana', countMetric:'deaths', countLabel:'ÓBITOS NÃO FETAIS',
    tableSearchSummary:'Buscar semana', tableSearchDetail:'Buscar residência, perfil ou estabelecimento'
  };
  reportConfigurations['sim-mortalidade-infantil'] = {
    id:'sim-mortalidade-infantil', system:'sim', systemCode:'SIM · SINASC', kind:'INFANTIL', remoteSource:true, tableMode:'flat', firstYear:2010,
    systemLabel:'SIM · SINASC', sourceLabel:'óbitos e nascidos vivos em bases públicas', defaultUf:'PA', defaultMunicipalityCode:'150140',
    workspaceTitle:'Mortalidade infantil', introLabel:'SAÚDE MATERNO-INFANTIL · SIM · SINASC', introTitle:'Mortalidade infantil.',
    introDescription:'Óbitos antes de um ano, nascimentos e causas pelo município de residência.',
    setupTitle:'Mortalidade infantil', setupDescription:'Escolha o município de residência e os meses. Para consultar a taxa anual, selecione os 12 meses de um ano anterior ao atual.',
    emptyMessage:'Escolha município de residência e período para consultar óbitos infantis e nascidos vivos.', municipalityLabel:'MUNICÍPIO DE RESIDÊNCIA',
    filterNote:'O município selecionado é a residência da criança. Adicione filtros opcionais para faixa etária, sexo, raça/cor, causa, peso ao nascer, gestação, idade materna, parto e local do óbito. “Local do óbito” é a categoria do lugar; o CNES de ocorrência identifica a unidade registrada. As opções seguem os campos disponíveis no SIM; use Ctrl ou Command para marcar várias categorias.',
    methodTitle:'Como interpretar este relatório:', methodText:' os óbitos não fetais antes de um ano são separados em 0–6, 7–27 e 28–364 dias. A taxa anual bruta usa óbitos do ano divididos por nascidos vivos do mesmo ano, multiplicados por mil. Dados recentes podem ser revistos.',
    summaryTitle:'Mortalidade infantil', countMetric:'deaths', countLabel:'ÓBITOS < 1 ANO', tableSearchSummary:'Buscar causa básica ou CID-10', tableSearchDetail:'Buscar causa básica ou CID-10', filters:simInfantMortalityFilterDefinitions
  };
  reportConfigurations['srag-semanal'] = {
    id:'srag-semanal', system:'srag', systemCode:'SIVEP-GRIPE', kind:'SRAG', remoteSource:true, tableMode:'flat', firstYear:2025,
    systemLabel:'SIVEP-Gripe · Vigilância', sourceLabel:'banco público de SRAG', defaultUf:'PA',
    workspaceTitle:'Síndrome respiratória grave · SIVEP-Gripe', introLabel:'VIGILÂNCIA RESPIRATÓRIA · SIVEP-GRIPE', introTitle:'SRAG por semana epidemiológica.',
    introDescription:'Acompanhe casos graves por semana, agente respiratório, UTI e evolução.',
    setupTitle:'Síndrome respiratória grave', setupDescription:'Escolha o município de residência e o mês do início dos sintomas. A primeira leitura do banco anual pode levar alguns minutos.',
    emptyMessage:'Escolha um município de residência e um mês para acompanhar a evolução semanal da SRAG.', municipalityLabel:'MUNICÍPIO DE RESIDÊNCIA',
    filterNote:'Os casos são agrupados pela semana epidemiológica do início dos sintomas. Dados recentes podem mudar após investigação.',
    methodTitle:'Como ler a evolução:', methodText:' os totais representam registros de síndrome respiratória aguda grave, não todas as infecções respiratórias. Os agentes seguem a classificação final do SIVEP-Gripe; UTI e óbitos são evoluções dos casos apresentados. Semanas recentes podem estar incompletas.',
    summaryTitle:'SRAG por semana epidemiológica', countMetric:'cases', countLabel:'CASOS DE SRAG',
    tableSearchSummary:'Buscar semana epidemiológica', tableSearchDetail:'Buscar faixa etária', filters:{}
  };
  reportConfigurations['sinasc-maternidades'] = {
    id:'sinasc-maternidades', system:'sinasc', systemCode:'SINASC', kind:'NASCIMENTOS', remoteSource:true, tableMode:'flat', firstYear:2010,
    systemLabel:'SINASC · NASCIDOS VIVOS', sourceLabel:'nascimentos públicos do SINASC', defaultUf:'PA', defaultMunicipalityCode:'150140',
    workspaceTitle:'Nascimentos e perfil materno-infantil · SINASC', introLabel:'SAÚDE MATERNO-INFANTIL · SINASC', introTitle:'Nascimentos e perfil materno-infantil.',
    introDescription:'Nascimentos, pré-natal, partos, prematuridade e baixo peso por estabelecimento.',
    setupTitle:'Nascimentos e perfil materno-infantil', setupDescription:'Escolha o município e o período dos nascimentos. Adicione recortes opcionais de residência, parto, pré-natal e perfil materno-infantil.',
    emptyMessage:'Escolha UF, município de ocorrência e ao menos um mês para consultar os nascidos vivos em estabelecimentos de saúde.',
    municipalityLabel:'MUNICÍPIO DO NASCIMENTO',
    filterNote:'Os filtros são opcionais e atuam antes dos totais. Use Ctrl ou Command para escolher várias opções no mesmo filtro; filtros diferentes são combinados. O município principal é o local do nascimento.',
    methodTitle:'Como interpretar este relatório:', methodText:' cada linha representa um estabelecimento no período selecionado. Os valores contam nascidos vivos, não partos. Percentuais usam apenas registros com o campo correspondente informado; dados preliminares podem ser revistos.',
    summaryTitle:'Nascimentos e perfil materno-infantil', countMetric:'births', countLabel:'NASCIDOS VIVOS',
    tableSearchSummary:'Buscar estabelecimento ou CNES', tableSearchDetail:'Buscar residência, parto ou outro dado', filters:sinascFilterDefinitions
  };
  reportConfigurations['sisagua-residual-desinfetante'] = {
    id:'sisagua-residual-desinfetante', system:'sisagua', systemCode:'SISAGUA', kind:'RAD', remoteSource:true, tableMode:'flat', firstYear:2014,
    systemLabel:'SISAGUA · VIGIÁGUA', sourceLabel:'análises públicas do SISAGUA', defaultUf:'PA', defaultMunicipalityCode:'150140',
    workspaceTitle:'Residual de desinfetante na água · SISAGUA', introLabel:'VIGILÂNCIA AMBIENTAL · SISAGUA', introTitle:'Amostras analisadas para residual de desinfetante.',
    introDescription:'Análises de cloro residual livre, cloro combinado e dióxido de cloro feitas pela vigilância, comparadas ao mínimo da Diretriz Nacional.',
    setupTitle:'Residual de agente desinfetante na água', setupDescription:'Escolha o município e os meses da coleta. A primeira leitura do arquivo anual do SISAGUA pode levar alguns minutos.',
    emptyMessage:'Escolha um município e ao menos um mês para comparar as análises RAD da vigilância ao mínimo da Diretriz Nacional.',
    municipalityLabel:'MUNICÍPIO DA COLETA', municipalityPlaceholder:'Selecione o município da coleta',
    monthLabel:'MÊS DA COLETA', monthHelp:'O mês usa a data da coleta. Para o resultado anual do PQA-VS, selecione os 12 meses.', competenceLabel:'MÊS DA COLETA',
    locationHelp:'Escolha o município onde as amostras de água foram coletadas.', availabilityText:'Município da coleta · escolha os meses para comparar ao mínimo da diretriz.',
    missingMunicipalityMessage:'Selecione o município da coleta.', loaderDetail:'análises de residual desinfetante do município',
    filterNote:'O relatório não tem filtros adicionais: o indicador considera todas as formas de abastecimento.',
    methodTitle:'Como ler o indicador:', methodText:' o numerador soma as análises de cloro residual livre, cloro residual combinado e dióxido de cloro registradas pela vigilância no SISAGUA; o denominador é o mínimo mensal da Diretriz Nacional para a população do município. Resultado = analisadas ÷ mínimo × 100. Coletas por surto ou desastre ficam fora da conta.',
    summaryTitle:'Análises RAD e cumprimento da diretriz', detailTitlePrefix:'Sistemas e soluções de abastecimento', backLabel:'← Meses',
    itemLabel:'meses', detailItemLabel:'sistemas e soluções de abastecimento', countMetric:'rad', countLabel:'ANÁLISES RAD',
    tableSearchSummary:'Buscar município', tableSearchDetail:'Buscar sistema, solução ou forma de abastecimento', monthlyDetail:true, filters:{}
  };
  const pqavsBase = {
    system:'pqavs', systemCode:'SINAN', remoteSource:true, tableMode:'flat', firstYear:2017, defaultUf:'PA', defaultMunicipalityCode:'150140',
    systemLabel:'SINAN · PQA-VS', sourceLabel:'bases públicas do SINAN', municipalityPlaceholder:'Selecione o município', missingMunicipalityMessage:'Selecione o município.',
    monthHelp:'Para o resultado anual do PQA-VS, selecione os 12 meses. Bases preliminares mudam a cada atualização do DATASUS.',
    availabilityText:'Escolha os meses · a primeira leitura de cada base nacional do SINAN pode levar alguns minutos.',
    filterNote:'Este indicador não tem filtros adicionais.', methodTitle:'Como ler o indicador:', itemLabel:'meses', countMetric:'numerator', countLabel:'NUMERADOR',
    tableSearchSummary:'Buscar mês', tableSearchDetail:'Buscar mês', filters:{}
  };
  reportConfigurations['pqavs-obitos-arboviroses'] = {
    ...pqavsBase, id:'pqavs-obitos-arboviroses', kind:'ARBO', competenceLabel:'COMPETÊNCIA DA NOTIFICAÇÃO',
    workspaceTitle:'Óbitos por dengue e chikungunya encerrados · PQA-VS', introLabel:'PQA-VS 2025 · INDICADOR 8 · SINAN', introTitle:'Óbitos suspeitos de dengue e chikungunya encerrados em até 60 dias.',
    introDescription:'Proporção de óbitos suspeitos encerrados em até 60 dias após a notificação. Meta: 75%.',
    setupTitle:'Óbitos suspeitos de dengue e chikungunya', setupDescription:'Escolha o município e os meses de notificação. Selecione os 12 meses para o resultado anual.',
    emptyMessage:'Escolha o município e os meses de notificação para acompanhar o encerramento dos óbitos suspeitos.',
    municipalityLabel:'MUNICÍPIO', monthLabel:'MÊS DA NOTIFICAÇÃO', locationHelp:'O município pode ser o de notificação (padrão) ou o de residência.', loaderDetail:'óbitos suspeitos de dengue e chikungunya',
    showOptionalFilters:true, staticFilterOptions:true,
    filters:{
      basis:{ label:'Município considerado', field:'basis', nameField:'basisName', queryKey:'base', parameter:true, defaultValue:'notification', sourceLabel:'SINAN · ID_MUNICIP (notificação) / ID_MN_RESI (residência)', options:[['notification','Município de notificação'],['residence','Município de residência']] },
      cnesManagement:{ label:'Gestão da unidade notificadora', field:'cnesManagementCode', nameField:'cnesManagementName', queryKey:'cnes_gestao', sourceLabel:'CNES na competência · cadastro atual se ausente', options:[['MUNICIPAL','Gestão municipal'],['ESTADUAL','Gestão estadual'],['DUPLA','Dupla gestão'],['NAO_INFORMADA','Gestão não informada']] }
    },
    filterNote:'A gestão é associada ao CNES da unidade notificadora. Este filtro cria um recorte analítico por gestão; o resultado filtrado não substitui a apuração municipal oficial do PQA-VS.',
    methodText:' numerador = óbitos (evolução 2, 3 ou 4) com classificação final de dengue, chikungunya ou descartado, encerrados em até 60 dias da notificação. Denominador = todos os óbitos suspeitos, menos os ainda abertos dentro dos 60 dias. Dengue e chikungunya são somados.',
    summaryTitle:'Encerramento dos óbitos suspeitos de arboviroses',
    monthlyDetail:true, backLabel:'← Meses', detailTitlePrefix:'Óbitos suspeitos notificados', detailItemLabel:'óbitos suspeitos', tableSearchDetail:'Buscar unidade, CNES, classificação ou situação'
  };
  reportConfigurations['pqavs-contatos-hanseniase'] = {
    ...pqavsBase, id:'pqavs-contatos-hanseniase', kind:'HANS', competenceLabel:'MÊS · ANO DA AVALIAÇÃO', allMonthsAvailable:true,
    workspaceTitle:'Casos de hanseníase e contatos examinados · PQA-VS', introLabel:'VIGILÂNCIA · SINAN · PQA-VS 2025', introTitle:'Casos de hanseníase e contatos examinados.',
    introDescription:'Veja os casos registrados no período e, separadamente, o acompanhamento dos contatos nas coortes usadas pelo indicador. Meta do indicador: ≥ 82%.',
    setupTitle:'Contatos examinados de hanseníase', setupDescription:'Escolha o ano da avaliação e os meses. O relatório busca os casos PB do ano anterior e MB de dois anos antes.',
    emptyMessage:'Escolha o município de residência e o ano da avaliação para ver as coortes de hanseníase.',
    municipalityLabel:'MUNICÍPIO DE RESIDÊNCIA ATUAL', monthLabel:'MÊS DO DIAGNÓSTICO', monthHelp:'O ano é o da avaliação; cada mês soma os casos PB diagnosticados naquele mês do ano anterior e os MB de dois anos antes. Selecione os 12 meses para o resultado.',
    locationHelp:'Os casos são contados pelo município de residência atual.', loaderDetail:'coortes de hanseníase (PB e MB)',
    showOptionalFilters:true, staticFilterOptions:true,
    filters:{ cnesManagement:{ label:'Gestão da unidade notificadora', field:'cnesManagementCode', nameField:'cnesManagementName', queryKey:'cnes_gestao', sourceLabel:'CNES na competência · cadastro atual se ausente', options:[['MUNICIPAL','Gestão municipal'],['ESTADUAL','Gestão estadual'],['DUPLA','Dupla gestão'],['NAO_INFORMADA','Gestão não informada']] } },
    filterNote:'A gestão usa o CNES da unidade notificadora. O recorte por gestão exclui registros sem CNES válido e é uma análise da coorte, não a pontuação municipal oficial do PQA-VS.',
    methodText:' numerador = contatos examinados e denominador = contatos registrados dos casos novos das coortes (PB do ano anterior, MB de dois anos antes), excluindo erro diagnóstico e transferências para fora do município.',
    summaryTitle:'Contatos examinados nas coortes de hanseníase',
    monthlyDetail:true, backLabel:'← Meses', detailTitlePrefix:'Casos novos das coortes', detailItemLabel:'casos novos', tableSearchDetail:'Buscar unidade, CNES, coorte ou situação'
  };
  reportConfigurations['pqavs-contatos-tuberculose'] = {
    ...pqavsBase, id:'pqavs-contatos-tuberculose', kind:'TUBE', competenceLabel:'MÊS DO DIAGNÓSTICO',
    workspaceTitle:'Casos de tuberculose e contatos examinados · PQA-VS', introLabel:'VIGILÂNCIA · SINAN · PQA-VS 2025', introTitle:'Casos de tuberculose e contatos examinados.',
    introDescription:'Veja os casos registrados no período e, separadamente, os casos elegíveis e o acompanhamento dos contatos. Meta do indicador: 70%.',
    setupTitle:'Contatos examinados de tuberculose pulmonar', setupDescription:'Escolha o município de residência e os meses do diagnóstico. Selecione os 12 meses para o resultado anual.',
    emptyMessage:'Escolha o município de residência e os meses do diagnóstico para acompanhar os contatos examinados.',
    municipalityLabel:'MUNICÍPIO', monthLabel:'MÊS DO DIAGNÓSTICO', locationHelp:'Escolha abaixo qual município da notificação será considerado.', loaderDetail:'casos novos de tuberculose pulmonar',
    showOptionalFilters:true, staticFilterOptions:true,
    filters:{ basis:{ label:'Município considerado', field:'basis', nameField:'basisName', queryKey:'base', parameter:true, defaultValue:'residence', sourceLabel:'SINAN · ID_MN_RESI / ID_MUNIC_A / ID_MUNICIP', options:[['residence','Residência informada na notificação'],['current','Município atual do acompanhamento (após transferência)'],['notification','Município de notificação']] } },
    filterNote:'A ficha manda usar a linha "Mun Res BR2" do TabWin sem dizer qual campo é. O padrão é a residência informada na notificação; confira com a sua vigilância.',
    methodText:' numerador = contatos examinados e denominador = contatos identificados dos casos novos de TB pulmonar (ou pulmonar + extrapulmonar) com baciloscopia, cultura ou teste rápido molecular positivo.',
    summaryTitle:'Contatos de casos novos de TB pulmonar confirmada',
    monthlyDetail:true, backLabel:'← Meses', detailTitlePrefix:'Casos novos de TB pulmonar confirmada', detailItemLabel:'casos novos', tableSearchDetail:'Buscar data, confirmação ou situação'
  };
  reportConfigurations['pqavs-sifilis-congenita'] = {
    ...pqavsBase, id:'pqavs-sifilis-congenita', kind:'SIFC', competenceLabel:'MÊS DO DIAGNÓSTICO',
    workspaceTitle:'Sífilis congênita e em gestantes · PQA-VS', introLabel:'PQA-VS 2025 · INDICADOR 11 · SINAN', introTitle:'Sífilis congênita em relação à sífilis em gestantes.',
    introDescription:'Casos de sífilis congênita em menores de 1 ano sobre casos de sífilis em gestantes, por residência. Meta: reduzir 1 ponto percentual sobre o ano base.',
    setupTitle:'Sífilis congênita e em gestantes', setupDescription:'Escolha o município de residência e os meses do diagnóstico. Selecione os 12 meses para o resultado anual.',
    emptyMessage:'Escolha o município de residência e os meses do diagnóstico para comparar sífilis congênita e em gestantes.',
    municipalityLabel:'MUNICÍPIO DE RESIDÊNCIA', monthLabel:'MÊS DO DIAGNÓSTICO', locationHelp:'Os casos são contados pelo município de residência.', loaderDetail:'sífilis congênita e em gestantes',
    methodText:' indicador = casos de sífilis congênita em menores de 1 ano ÷ casos de sífilis em gestantes × 100, pelo ano de diagnóstico e município de residência. Quanto menor, melhor.',
    summaryTitle:'Sífilis congênita em relação à sífilis em gestantes'
  };
  reportConfigurations['pqavs-violencia-raca-cor'] = {
    ...pqavsBase, id:'pqavs-violencia-raca-cor', kind:'VIOL', competenceLabel:'MÊS DA NOTIFICAÇÃO',
    workspaceTitle:'Raça/cor nas notificações de violência · PQA-VS', introLabel:'PQA-VS 2025 · INDICADOR 14 · SINAN', introTitle:'Preenchimento válido de raça/cor nas notificações de violência.',
    introDescription:'Proporção de notificações de violência interpessoal e autoprovocada com raça/cor válida. Meta: 95%.',
    setupTitle:'Raça/cor nas notificações de violência', setupDescription:'Escolha o município de notificação e os meses. Selecione os 12 meses para o resultado anual.',
    emptyMessage:'Escolha o município de notificação e os meses para medir o preenchimento de raça/cor.',
    municipalityLabel:'MUNICÍPIO DE NOTIFICAÇÃO', monthLabel:'MÊS DA NOTIFICAÇÃO', locationHelp:'As notificações são contadas pelo município de notificação.', loaderDetail:'notificações de violência',
    methodText:' numerador = notificações com raça/cor Branca, Preta, Amarela, Parda ou Indígena; denominador = todas as notificações de violência interpessoal e autoprovocada. Ignorado ou em branco não vale.',
    summaryTitle:'Raça/cor nas notificações de violência'
  };
  reportConfigurations['chagas-aguda-cronica'] = {
    ...pqavsBase, id:'chagas-aguda-cronica', kind:'CHAG', competenceLabel:'MÊS DA NOTIFICAÇÃO', defaultMunicipalityCode:'150010',
    systemLabel:'SINAN · e-SUS Notifica', sourceLabel:'bases públicas do SINAN e do e-SUS Notifica',
    workspaceTitle:'Doença de Chagas aguda e crônica', introLabel:'VIGILÂNCIA EPIDEMIOLÓGICA · SINAN · e-SUS NOTIFICA', introTitle:'Doença de Chagas: forma aguda e forma crônica.',
    introDescription:'Notificações e casos confirmados da forma aguda (SINAN), com transmissão oral e óbitos, e as notificações da forma crônica no e-SUS Notifica (desde 2023).',
    setupTitle:'Doença de Chagas aguda e crônica', setupDescription:'Escolha o município e os meses de notificação. Selecione os 12 meses para ver o ano inteiro.',
    emptyMessage:'Escolha o município e os meses de notificação para ver os casos de doença de Chagas.',
    municipalityLabel:'MUNICÍPIO', monthLabel:'MÊS DA NOTIFICAÇÃO', locationHelp:'O município pode ser o de residência (padrão) ou o de notificação.', loaderDetail:'notificações de doença de Chagas aguda e crônica',
    monthHelp:'Selecione os 12 meses para ver o ano inteiro. Bases preliminares mudam a cada atualização do DATASUS.',
    availabilityText:'Escolha os meses · a primeira leitura das bases nacionais pode levar alguns minutos.',
    showOptionalFilters:true, staticFilterOptions:true,
    filters:{
      basis:{ label:'Município considerado', field:'basis', nameField:'basisName', queryKey:'base', parameter:true, defaultValue:'residence', sourceLabel:'SINAN · ID_MN_RESI / ID_MUNICIP · e-SUS Notifica · CD_MN_RESI / CD_MUNICIP', options:[['residence','Município de residência'],['notification','Município de notificação']] },
      cnesManagement:{ label:'Gestão da unidade notificadora', field:'cnesManagementCode', nameField:'cnesManagementName', queryKey:'cnes_gestao', sourceLabel:'CNES na competência · cadastro atual se ausente', options:[['MUNICIPAL','Gestão municipal'],['ESTADUAL','Gestão estadual'],['DUPLA','Dupla gestão'],['NAO_INFORMADA','Gestão não informada']] }
    },
    filterNote:'A gestão é associada ao CNES da unidade notificadora. O município considerado continua sendo residência ou notificação, conforme sua seleção.',
    methodTitle:'Como ler o relatório:', methodText:' na forma aguda, confirmados = classificação final confirmada e óbitos = evolução "óbito por doença de Chagas aguda". A forma crônica vem da base tratada pelo Ministério da Saúde no e-SUS Notifica, disponível a partir de 2023.',
    summaryTitle:'Doença de Chagas por mês de notificação', countMetric:'acuteConfirmed', countLabel:'CONFIRMADOS AGUDA',
    monthlyDetail:true, backLabel:'← Meses', detailTitlePrefix:'Notificações de doença de Chagas', detailItemLabel:'notificações', tableSearchDetail:'Buscar unidade, CNES, residência, forma ou classificação'
  };
  const siaApacFilterDefinitions = {
    manager:{ label:'Gestor da produção', field:'apacManagerCode', nameField:'apacManagerName', responseKey:'apacManagers', queryKey:'gestor', sourceLabel:'SIA · AP_GESTAO / GESTAO', searchable:true, searchPlaceholder:'Buscar município gestor…' },
    management:{ label:'Tipo de gestão', field:'apacManagement', nameField:'apacManagementName', queryKey:'gestao', sourceLabel:'SIA · AP_GESTAO / GESTAO', options:[['state','Gestão estadual'],['municipal','Gestão municipal']] },
    legalNature:{ label:'Natureza jurídica', field:'apacLegalNature', nameField:'apacLegalNatureName', queryKey:'natureza_juridica', sourceLabel:'SIA · AP_NATJUR / NAT_JUR', options:[['1','Administração pública'],['2','Entidade empresarial'],['3','Entidade sem fins lucrativos'],['4','Pessoa física']] },
    patientResidence:{ label:'Município de residência do paciente', field:'apacResidence', nameField:'apacResidenceName', queryKey:'residencia_paciente', sourceLabel:'SIA · AP_MUNPCN / MUNPAC / IBGE', searchable:true, searchPlaceholder:'Buscar município de residência…' },
    sex:{ label:'Sexo do paciente', field:'apacSex', nameField:'apacSexName', queryKey:'sexo', sourceLabel:'SIA · AP_SEXO / SEXOPAC', options:[['M','Masculino'],['F','Feminino']] },
    ageGroup:{ label:'Faixa etária do paciente', field:'apacAgeGroup', nameField:'apacAgeGroupName', queryKey:'faixa_etaria', sourceLabel:'SIA · AP_NUIDADE / IDADEPAC', options:[['0-17','0 a 17 anos'],['18-39','18 a 39 anos'],['40-59','40 a 59 anos'],['60+','60 anos ou mais']] }
  };
  const siaApacBase = {
    system:'sia', systemCode:'SIA', tableMode:'flat', filters:siaApacFilterDefinitions, staticFilterOptions:true, allMunicipalityFilters:['patientResidence'], municipalityLabel:'MUNICÍPIO DO ESTABELECIMENTO',
    filterNote:'O município escolhido acima filtra o local do estabelecimento. Gestor da produção usa o código municipal registrado em AP_GESTAO / GESTAO; ao ativar Gestão municipal no início, esse código é aplicado automaticamente. Tipo de gestão distingue gestor municipal ou estadual. A natureza jurídica usa o primeiro dígito do código CNES.',
    detailPrefix:'Procedimentos SIGTAP', detailTitlePrefix:'Procedimentos', detailCountLabel:'PROCEDIMENTOS',
    tableSearchSummary:'Buscar estabelecimento ou CNES', tableSearchDetail:'Buscar código SIGTAP ou procedimento'
  };
  reportConfigurations['sia-apac-oncologia'] = {
    ...siaApacBase, id:'sia-apac-oncologia', kind:'AQ', alwaysOptionalKinds:['AR'], sourceLabel:'APAC de oncologia', systemLabel:'SIA/SUS · APAC',
    workspaceTitle:'Oncologia · APAC · SIA/SUS', introLabel:'ALTA COMPLEXIDADE · SIA/SUS · APAC', introTitle:'Quimioterapia e radioterapia por estabelecimento.',
    introDescription:'Pacientes, APACs e valores de quimioterapia (AQ) e radioterapia (AR) por estabelecimento, com detalhamento por procedimento SIGTAP.',
    setupTitle:'Oncologia · quimioterapia e radioterapia', setupDescription:'Escolha a UF e a competência. Vários meses exigem bases já baixadas. O município é opcional.',
    emptyMessage:'Escolha a UF e a competência para ver as APACs de quimioterapia e radioterapia.',
    methodTitle:'Como ler o relatório:', methodText:' cada APAC é uma autorização de alta complexidade apresentada no mês. Pacientes distintos usam o CNS cifrado pelo DATASUS; somar meses conta a mesma pessoa mais de uma vez.',
    summaryTitle:'Oncologia por estabelecimento', countMetric:'patients', countLabel:'PACIENTES DISTINTOS', valueMetric:'value', valueLabel:'VALOR APROVADO'
  };
  reportConfigurations['sia-apac-dialise'] = {
    ...siaApacBase, id:'sia-apac-dialise', kind:'ATD', sourceLabel:'APAC de terapia renal substitutiva', systemLabel:'SIA/SUS · APAC',
    workspaceTitle:'Diálise · APAC · SIA/SUS', introLabel:'ALTA COMPLEXIDADE · SIA/SUS · APAC', introTitle:'Terapia renal substitutiva por estabelecimento.',
    introDescription:'Pacientes em diálise, APACs, novos tratamentos, óbitos e valores por estabelecimento, com detalhamento por procedimento SIGTAP.',
    setupTitle:'Terapia renal substitutiva · diálise', setupDescription:'Escolha a UF e a competência. Vários meses exigem bases já baixadas. O município é opcional.',
    emptyMessage:'Escolha a UF e a competência para ver as APACs de terapia renal substitutiva.',
    methodTitle:'Como ler o relatório:', methodText:' cada APAC é uma autorização de tratamento dialítico apresentada no mês. APACs iniciais marcam novos pacientes; óbito e transferência vêm do motivo de saída da APAC.',
    summaryTitle:'Diálise por estabelecimento', countMetric:'patients', countLabel:'PACIENTES DISTINTOS', valueMetric:'value', valueLabel:'VALOR APROVADO'
  };
  reportConfigurations['sia-raas-caps'] = {
    ...siaApacBase, id:'sia-raas-caps', kind:'PS', sourceLabel:'RAAS psicossocial', systemLabel:'SIA/SUS · RAAS',
    workspaceTitle:'CAPS · RAAS · SIA/SUS', introLabel:'SAÚDE MENTAL · SIA/SUS · RAAS', introTitle:'Atenção psicossocial nos CAPS.',
    introDescription:'Pacientes acompanhados e ações registradas pelos CAPS na RAAS, por estabelecimento, com pacientes em situação de rua e com uso de álcool e drogas.',
    setupTitle:'Atenção psicossocial · CAPS', setupDescription:'Escolha a UF e a competência. Vários meses exigem bases já baixadas. O município é opcional.',
    emptyMessage:'Escolha a UF e a competência para ver a produção dos CAPS.',
    methodTitle:'Como ler o relatório:', methodText:' a RAAS registra as ações de cada paciente no mês; não traz valor, porque os CAPS são custeados por incentivo. Pacientes distintos usam o CNS cifrado pelo DATASUS.',
    summaryTitle:'CAPS por estabelecimento', countMetric:'patients', countLabel:'PACIENTES DISTINTOS', valueMetric:'actions', valueLabel:'AÇÕES APROVADAS'
  };
  reportConfigurations['sim-mortalidade-materna-fetal'] = {
    ...pqavsBase, id:'sim-mortalidade-materna-fetal', systemCode:'SIM', kind:'DOMAT', firstYear:2010, competenceLabel:'MÊS DO ÓBITO',
    systemLabel:'SIM · SINASC', sourceLabel:'óbitos e nascidos vivos em bases públicas',
    workspaceTitle:'Mortalidade materna e fetal', introLabel:'SAÚDE MATERNO-INFANTIL · SIM · SINASC', introTitle:'Mortalidade materna, fetal e perinatal.',
    introDescription:'Óbitos maternos e fetais de residentes, com razão de mortalidade materna e taxa de mortalidade perinatal sobre os nascidos vivos do SINASC.',
    setupTitle:'Mortalidade materna e fetal', setupDescription:'Escolha o município de residência e os meses do óbito. Selecione os 12 meses para os indicadores do ano.',
    emptyMessage:'Escolha o município de residência e os meses para ver os óbitos maternos e fetais.',
    municipalityLabel:'MUNICÍPIO DE RESIDÊNCIA', monthLabel:'MÊS DO ÓBITO', locationHelp:'Óbitos e nascimentos são contados pelo município de residência.', loaderDetail:'óbitos maternos, fetais e nascidos vivos por residência',
    missingMunicipalityMessage:'Selecione o município de residência.',
    monthHelp:'O mês usa a data do óbito e do nascimento. Selecione os 12 meses para a razão de mortalidade materna e a taxa perinatal do ano.',
    availabilityText:'Escolha os meses · a primeira leitura dos arquivos do SIM e do SINASC pode levar alguns minutos.',
    showOptionalFilters:true, staticFilterOptions:true,
    filters:{
      deathType:{ label:'Tipo de óbito', field:'deathType', nameField:'deathTypeName', queryKey:'tipo_obito', sourceLabel:'SIM · DOMAT / DOFET', options:[['maternal','Óbito materno'],['fetalPerinatal','Óbito fetal com 22 semanas ou mais'],['fetalEarly','Óbito fetal antes de 22 semanas']] },
      ageGroup:{ label:'Idade da mulher ou da mãe', field:'ageGroup', nameField:'ageGroupName', queryKey:'faixa_etaria', sourceLabel:'SIM · IDADE / IDADEMAE', options:[['under20','Menos de 20 anos'],['20-34','20 a 34 anos'],['35+','35 anos ou mais'],['unknown','Não informada']] },
      deathPlace:{ label:'Local do óbito', field:'deathPlace', nameField:'deathPlaceName', queryKey:'local_obito', sourceLabel:'SIM · LOCOCOR', options:[['1','Hospital'],['2','Outro estabelecimento de saúde'],['3','Domicílio'],['4','Via pública'],['5','Outro local'],['6','Aldeia indígena'],['unknown','Ignorado / não informado']] },
      investigation:{ label:'Investigação', field:'investigation', nameField:'investigationName', queryKey:'investigacao', sourceLabel:'SIM · DTINVESTIG / DTCONINV / DTCONCASO', options:[['yes','Investigado'],['no','Sem investigação registrada']] }
    },
    filterNote:'Os filtros valem para os óbitos maternos e fetais. Nascidos vivos e óbitos de 0 a 6 dias não são filtrados; por isso, com filtros, a razão de mortalidade materna e a taxa perinatal não são calculadas.', methodTitle:'Como ler o relatório:',
    methodText:' RMM = óbitos maternos ÷ nascidos vivos × 100 mil. Taxa perinatal = (fetais com 22 semanas ou mais + óbitos de 0 a 6 dias) ÷ (nascidos vivos + fetais com 22 semanas ou mais) × mil. Tudo por município de residência.',
    summaryTitle:'Óbitos maternos e fetais por mês', countMetric:'maternal', countLabel:'ÓBITOS MATERNOS',
    monthlyDetail:true, backLabel:'← Meses', detailTitlePrefix:'Óbitos maternos e fetais', detailItemLabel:'óbitos', tableSearchDetail:'Buscar estabelecimento, CNES, causa ou município'
  };
  reportConfigurations['pqavs-cobertura-vacinal'] = {
    ...pqavsBase, id:'pqavs-cobertura-vacinal', systemCode:'PNI', kind:'PNI', firstYear:2026, competenceLabel:'MÊS DA VACINAÇÃO',
    systemLabel:'PNI · SINASC · PQA-VS', sourceLabel:'doses aplicadas do PNI e nascidos vivos do SINASC',
    workspaceTitle:'Cobertura vacinal infantil · PQA-VS', introLabel:'PQA-VS 2025 · INDICADOR 4 · PNI · SINASC', introTitle:'Cobertura das vacinas selecionadas em crianças de até 1 ano.',
    introDescription:'Pentavalente (3ª dose), poliomielite (3ª dose), pneumocócica 10-valente (2ª dose) e tríplice viral (1ª dose) de moradores, sobre os nascidos vivos do SINASC. Meta: 95% em cada uma.',
    setupTitle:'Cobertura vacinal infantil · indicador 4', setupDescription:'Escolha o município de residência e os meses da vacinação. Selecione os 12 meses para o resultado anual.',
    emptyMessage:'Escolha o município de residência e os meses para ver a cobertura das quatro vacinas.',
    municipalityLabel:'MUNICÍPIO DE RESIDÊNCIA', monthLabel:'MÊS DA VACINAÇÃO', locationHelp:'Doses e nascimentos são contados pelo município de residência da criança e da mãe.', loaderDetail:'doses aplicadas e nascidos vivos por residência',
    missingMunicipalityMessage:'Selecione o município de residência.',
    monthHelp:'O mês usa a data da vacinação. O Ministério publica cada mês com cerca de 6 semanas de atraso; os meses recentes são preliminares.',
    availabilityText:'Escolha os meses · os totais do PNI são lidos da release de dados do TabulaSUS; a primeira leitura do SINASC pode levar alguns minutos.',
    filterNote:'Este indicador não tem filtros adicionais.', methodTitle:'Como ler o indicador:',
    methodText:' cobertura = doses da última dose do esquema em crianças de até 1 ano ÷ nascidos vivos × 100, por residência. Cada vacina com 95% ou mais vale 25% no resultado do indicador.',
    summaryTitle:'Cobertura das vacinas do indicador 4 por mês', countMetric:'penta', countLabel:'DOSES · PENTA 3ª',
    monthlyDetail:true, backLabel:'← Meses', detailTitlePrefix:'Vacinas aplicadas em moradores', detailItemLabel:'doses', tableSearchDetail:'Buscar vacina ou dose'
  };
  reportConfigurations['pqavs-aplicacoes-estabelecimento'] = {
    ...pqavsBase, id:'pqavs-aplicacoes-estabelecimento', systemCode:'PNI', kind:'PNI', firstYear:2026, competenceLabel:'MÊS DA APLICAÇÃO',
    systemLabel:'PNI · RNDS · CNES', sourceLabel:'aplicações de vacinas registradas no PNI',
    workspaceTitle:'Aplicações por estabelecimento · PNI', introLabel:'IMUNIZAÇÃO · PRODUÇÃO', introTitle:'Aplicações de vacinas por estabelecimento.',
    introDescription:'Compare doses aplicadas por unidade e vacina, com filtros para faixa etária, sexo, raça/cor, bairro cadastral e residência.',
    setupTitle:'Aplicações por estabelecimento', setupDescription:'Escolha a UF, o município de aplicação e as competências. A consulta mostra os registros agregados por CNES.',
    emptyMessage:'Escolha o município da aplicação e ao menos uma competência para consultar os registros do PNI por unidade.',
    municipalityLabel:'MUNICÍPIO DA APLICAÇÃO', locationHelp:'O município selecionado corresponde ao estabelecimento aplicador; a residência do usuário aparece como dimensão da tabela.',
    monthLabel:'MÊS DA APLICAÇÃO', loaderDetail:'aplicações de vacinas agrupadas por estabelecimento e CNES',
    missingMunicipalityMessage:'Selecione o município da aplicação.',
    monthHelp:'A consulta respeita a competência de aplicação publicada pelo PNI. Competências recentes podem ainda receber atualizações.',
    availabilityText:'Escolha as competências · doses agrupadas por CNES, vacina, dose, idade, estratégia e residência.',
    filterNote:'A matriz mostra totais agregados por estabelecimento e vacina. O bairro é o endereço cadastral da unidade no CNES; a base não informa o bairro de residência do usuário.',
    methodTitle:'Como interpretar esta tabela:',
    methodText:' apresenta doses registradas por unidade aplicadora e vacina. A faixa etária e o sexo são dimensões do registro PNI quando disponíveis; o bairro corresponde ao endereço cadastral da unidade no CNES. A matriz não representa cobertura vacinal por estabelecimento.',
    summaryTitle:'Aplicações por estabelecimento', tableSearchSummary:'Buscar unidade, CNES, vacina, dose ou estratégia', filters:{
      cnesManagement:{ ...sihSpFilterDefinitions.cnesManagement, label:'Gestão atual do estabelecimento · CNES', sourceLabel:'Cadastro atual do CNES' }
    }
  };
  reportConfigurations['cnes-salas-imunizacao'] = {
    ...pqavsBase, id:'cnes-salas-imunizacao', system:'cnes', systemCode:'CNES', kind:'ST', remoteSource:true, tableMode:'flat', firstYear:2005,
    systemLabel:'CNES · INSTALAÇÕES FÍSICAS', sourceLabel:'salas de imunização cadastradas por estabelecimento',
    workspaceTitle:'Salas de imunização · CNES', introLabel:'ATENÇÃO PRIMÁRIA · ESTRUTURA', introTitle:'Salas de imunização por estabelecimento.',
    introDescription:'Consulte as salas de imunização registradas no CNES por competência, município e gestão.',
    setupTitle:'Estrutura de imunização no CNES', setupDescription:'Escolha o município e uma ou mais competências publicadas. O painel considera o cadastro estrutural mensal do CNES.',
    emptyMessage:'Escolha o município e ao menos uma competência publicada para consultar as salas de imunização cadastradas.',
    municipalityLabel:'MUNICÍPIO DO ESTABELECIMENTO', locationHelp:'O município se refere ao endereço cadastrado para a unidade de saúde.',
    monthLabel:'COMPETÊNCIA DO CNES', loaderDetail:'estabelecimentos e salas de imunização cadastradas',
    missingMunicipalityMessage:'Selecione o município dos estabelecimentos.',
    monthHelp:'A lista mostra apenas competências que já têm arquivo ST publicado no DATASUS.',
    availabilityText:'Escolha uma ou mais competências publicadas · instalações físicas do cadastro mensal do CNES.',
    showOptionalFilters:true, staticFilterOptions:true,
    filterNote:'A quantidade é a estrutura cadastrada no CNES. Ela não confirma que a sala esteja aberta ou em funcionamento.',
    methodTitle:'Como interpretar este painel:',
    methodText:' o CNES identifica sala de imunização pelo código de instalação 26 no cadastro mensal de estabelecimentos. O nome e o bairro vêm do cadastro público atual; gestão e vínculo SUS vêm da competência selecionada. O dado descreve estrutura registrada, não capacidade operacional.',
    summaryTitle:'Unidades com sala de imunização cadastrada', tableSearchSummary:'Buscar estabelecimento, CNES ou bairro',
    filters:{ cnesManagement:{ ...sihSpFilterDefinitions.cnesManagement, label:'Tipo de gestão · CNES', sourceLabel:'Arquivo da competência selecionada' } }
  };
  const params = new URLSearchParams(location.search);
  const linkedReportId = params.get('relatorio') === 'sia-pa-belem' ? 'sia-pa-producao' : params.get('relatorio');
  let activeReport = reportConfigurations[linkedReportId] || reportConfigurations['sia-pa-producao'];
  const defaultReportView = () => activeReport.id === 'sinan-saude-trabalhador' ? 'summary' : ['sinan','sim','srag','sinasc'].includes(activeReport.system) ? 'full' : 'summary';
  let filterDefinitions = activeReport.filters;
  filterCategories = Object.fromEntries(Object.keys(filterDefinitions).map((type) => [type, []]));
  const linkedYear = Number(params.get('ano')) || 0;
  const linkedMonths = [...new Set(params.getAll('mes').map(Number).filter((month) => month >= 1 && month <= 12))].sort((a, b) => a - b);
  const linkedCnes = (params.get('cnes') || '').replace(/\D/g, '').slice(0, activeReport.id === 'sia-pa-procedimentos' ? 10 : 7);
  const requestedAgravoCode = String(params.get('agravo') || '').toUpperCase();
  const linkedAgravoCode = activeReport.id === 'sinan-saude-trabalhador' && sinanWorkhealthAgravoCodes.has(requestedAgravoCode) ? requestedAgravoCode : '';
  const linkedAih = (params.get('aih') || '').replace(/\D/g, '').slice(0, 13);
  const linkedOriginCode = (params.get('origem') || '').replace(/\D/g, '').slice(0, 6);
  const linkedDestinationCode = (params.get('destino') || '').replace(/\D/g, '').slice(0, 6);
  const linkedReport = Object.prototype.hasOwnProperty.call(reportConfigurations, linkedReportId) || params.get('relatorio') === 'sia-pa-belem';
  let savedGlobalLocation = null;
  try { savedGlobalLocation = JSON.parse(window.localStorage.getItem('spptab-location-v1') || 'null'); } catch (_) {}
  const savedGlobalUf = stateNames[String(savedGlobalLocation?.uf || '').toUpperCase()] ? String(savedGlobalLocation.uf).toUpperCase() : '';
  const savedGlobalMunicipality = /^\d{6}$/.test(String(savedGlobalLocation?.municipalityCode || '')) ? String(savedGlobalLocation.municipalityCode) : '';
  const linkedUf = String(params.get('uf') || savedGlobalUf || 'PA').toUpperCase();
  const linkedMunicipality = params.has('municipio') ? (params.get('municipio') || '')
    : params.get('relatorio') === 'sia-pa-belem' ? '150140'
      : !params.has('uf') && savedGlobalUf === linkedUf ? savedGlobalMunicipality : '';
  const linkedManagerValues = params.getAll('gestor').map((value) => String(value || '').trim()).filter((value) => /^\d{6}$/.test(value)).slice(0, 100);
  const linkedManagerCode = linkedManagerValues[0] || (savedGlobalLocation?.useMunicipalManager && savedGlobalUf === linkedUf && savedGlobalMunicipality === linkedMunicipality ? savedGlobalMunicipality : '');
  const linkedFilters = { municipalityCode:linkedMunicipality };
  for (const [type, definition] of Object.entries(filterDefinitions)) {
    const values = type === 'manager'
      ? (linkedManagerValues.length ? linkedManagerValues : linkedManagerCode ? [linkedManagerCode] : [])
      : params.getAll(definition.queryKey);
    linkedFilters[definition.field] = values;
  }

  function applyGlobalManagerPreference(filters, searchParams = null) {
    if (!savedGlobalLocation?.useMunicipalManager || !savedGlobalMunicipality
      || savedGlobalUf !== selectedUf() || String(filters.municipalityCode || '') !== savedGlobalMunicipality) return filters;
    const entries = Object.entries(filterDefinitions);
    const manager = entries.find(([type]) => type === 'manager')
      || entries.find(([, definition]) => definition.field === 'cnesManagementCode');
    if (!manager) return filters;
    const [type, definition] = manager;
    if ((searchParams?.has(definition.queryKey)) || normalizeSelectedValues(filters[definition.field]).length) return filters;
    filters[definition.field] = type === 'manager'
      ? [savedGlobalMunicipality]
      : ['MUNICIPAL'];
    return filters;
  }
  applyGlobalManagerPreference(linkedFilters, params);

  function normalizeSelectedValues(value) {
    const values = Array.isArray(value) ? value : value == null || value === '' ? [] : [value];
    return [...new Set(values.map((item) => String(item).trim()).filter(Boolean))];
  }

  function summarizeSelectedNames(names) {
    if (names.length <= 3) return names.join(', ');
    return `${names.slice(0, 2).join(', ')} e mais ${names.length - 2}`;
  }

  function categoriesForFilter(type) {
    const categories = filterCategories[type] || [];
    if (type === 'professionalCbo') {
      const unique = new Map();
      for (const item of categories) {
        const code = String(item.value || '').replace(/\D/g, '');
        if (!/^\d{6}$/.test(code) || unique.has(code)) continue;
        const description = String(item.label || '').trim().replace(new RegExp(`^${code}\\s*(?:[-–—·:]\\s*)?`, 'i'), '').trim();
        unique.set(code, { value:code, label:`${code} - ${description || 'Descrição não informada'}` });
      }
      return [...unique.values()].sort((a, b) => a.label.localeCompare(b.label, 'pt-BR', { numeric:true, sensitivity:'base' }));
    }
    const municipality = municipalitySelect.value;
    if (activeReport.system !== 'sia' || type !== 'manager' || !municipality) return categories;
    const prefix = stateCodes[selectedUf()];
    const statewide = categories.filter((item) => {
      const code = String(item.value || '');
      const label = String(item.label || '').toLocaleLowerCase('pt-BR');
      return code.startsWith(prefix) && (code.endsWith('0000') || code.endsWith('9999') || label.includes('gestão estadual'));
    });
    const local = categories.filter((item) => String(item.value) === municipality);
    return [...new Map([...statewide, ...local].map((item) => [item.value, item])).values()];
  }

  function filtersFromParams(searchParams) {
    const preferred = { municipalityCode:activeReport.fixedMunicipalityCode || searchParams.get('municipio') || (searchParams.get('relatorio') === 'sia-pa-belem' ? '150140' : '') };
    for (const definition of Object.values(filterDefinitions)) preferred[definition.field] = searchParams.getAll(definition.queryKey);
    return applyGlobalManagerPreference(preferred, searchParams);
  }

  function selectedUf() { return activeReport.fixedUf || ufSelect.value || 'PA'; }
  function selectedOptionText(select, fallback) { return select.selectedOptions?.[0]?.textContent || fallback; }
  function selectedMonths() {
    return [...monthSelect.selectedOptions].map((option) => Number(option.value)).filter((month) => month >= 1 && month <= 12).sort((a, b) => a - b);
  }
  function allowedMonths(months, year = Number(yearSelect.value), uf = selectedUf()) {
    const valid = [...new Set(months.map(Number).filter((month) => month >= 1 && month <= 12))];
    if (activeReport.remoteSource || ['sia', 'sih'].includes(activeReport.system)) return valid;
    if (valid.length < 2) return valid;
    const downloaded = new Set(localMonths(year, uf));
    return valid.every((month) => downloaded.has(month)) ? valid : [valid[valid.length - 1]];
  }
  function closeMonthPicker(returnFocus = false) {
    if (!monthPickerMenu || monthPickerMenu.hidden) return;
    monthPickerMenu.hidden = true;
    monthPickerTrigger.setAttribute('aria-expanded', 'false');
    if (returnFocus) monthPickerTrigger.focus();
  }
  function updateMonthPicker() {
    if (!monthPickerOptions) return;
    const focusedMonth = monthPickerOptions.contains(document.activeElement) ? document.activeElement.value : '';
    const options = [...monthSelect.options].filter((option) => Number(option.value) >= 1 && Number(option.value) <= 12);
    const selected = selectedMonths();
    const downloaded = new Set(localMonths(Number(yearSelect.value), selectedUf()));
    const disabled = monthSelect.disabled || options.length === 0;
    monthPickerTrigger.disabled = disabled;
    if (!options.length) monthPickerTriggerText.textContent = monthSelect.options[0]?.textContent || 'Nenhuma competência disponível';
    else if (monthSelect.disabled) monthPickerTriggerText.textContent = 'Consultando DATASUS…';
    else if (!selected.length) monthPickerTriggerText.textContent = 'Selecione as competências';
    else if (selected.length === 1) monthPickerTriggerText.textContent = `${monthNames[selected[0] - 1]} de ${yearSelect.value || ''}`.trim();
    else monthPickerTriggerText.textContent = `${selected.length} competências selecionadas`;

    const localCount = selected.filter((month) => downloaded.has(month)).length;
    monthPickerCount.textContent = selected.length ? `${selected.length} selecionada(s) · ${localCount} na biblioteca` : 'Nenhuma competência selecionada';
    monthPickerOptions.replaceChildren();
    for (const option of options) {
      const month = Number(option.value);
      const label = document.createElement('label');
      label.className = 'setup-competency-option';
      const checkbox = document.createElement('input');
      checkbox.type = 'checkbox';
      checkbox.value = String(month);
      checkbox.checked = option.selected;
      checkbox.disabled = disabled;
      if (option.selected) label.classList.add('is-selected');
      const text = document.createElement('span');
      text.textContent = monthNames[month - 1];
      label.append(checkbox, text);
      if (downloaded.has(month)) {
        const localBadge = document.createElement('small');
        localBadge.textContent = 'Local';
        label.append(localBadge);
      }
      monthPickerOptions.append(label);
    }
    if (focusedMonth) monthPickerOptions.querySelector(`input[value="${focusedMonth}"]`)?.focus({ preventScroll:true });
    if (disabled) closeMonthPicker();
  }
  function setSelectedMonths(months) {
    const selected = new Set(allowedMonths(months));
    for (const option of monthSelect.options) option.selected = selected.has(Number(option.value));
    updateMonthPicker();
    monthSelect.dispatchEvent(new Event('change', { bubbles:true }));
  }
  function formatCompetencies(months, year) {
    const valid = [...new Set((months || []).map(Number).filter((month) => month >= 1 && month <= 12))].sort((a, b) => a - b);
    if (valid.length === 12) return `Ano de ${year}`;
    if (valid.length === 1) return `${monthNames[valid[0] - 1]} de ${year}`;
    if (!valid.length) return String(year);
    const names = valid.map((month) => monthNames[month - 1]);
    const joined = names.length === 2 ? names.join(' e ') : `${names.slice(0, -1).join(', ')} e ${names.at(-1)}`;
    return `${joined} de ${year}`;
  }

  function activateReport(reportId) {
    const next = reportConfigurations[reportId];
    if (!next) return false;
    const changed = activeReport.id !== next.id;
    activeReport = next;
    filterDefinitions = activeReport.filters;
    if (changed) {
      competencyRequest += 1;
      filterRequest += 1;
      activeFilterTypes = [];
      filterCategories = Object.fromEntries(Object.keys(filterDefinitions).map((type) => [type, []]));
      reportControlsReady = false;
      results.clear();
      setYears();
    }
    $('reportWorkspaceTitle').textContent = activeReport.workspaceTitle;
    $('reportSetupTitle').textContent = activeReport.setupTitle;
    $('reportSetupDescription').textContent = activeReport.setupDescription;
    $('reportEmptyMessage').textContent = activeReport.emptyMessage;
    const municipalityLabel = $('reportMunicipalityLabel');
    if (municipalityLabel) {
      const qualifier = document.createElement('small');
      qualifier.textContent = activeReport.fixedMunicipalityCode ? 'fixo' : activeReport.remoteSource ? 'obrigatório' : 'opcional';
      municipalityLabel.replaceChildren(document.createTextNode(`${activeReport.municipalityLabel} `), qualifier);
    }
    ufSelect.disabled = Boolean(activeReport.fixedUf);
    municipalitySelect.disabled = Boolean(activeReport.fixedMunicipalityCode);
    const optionalSection = document.querySelector('.setup-optional-section');
    if (optionalSection) optionalSection.hidden = Boolean(activeReport.id === 'sinan-saude-trabalhador' || activeReport.remoteSource && !activeReport.showOptionalFilters && !['sinan','sinasc'].includes(activeReport.system) && !['sim-mortalidade','sim-mortalidade-infantil','pqavs-aplicacoes-estabelecimento'].includes(activeReport.id));
    const monthLabel = $('reportMonthLabel');
    if (monthLabel) {
      const qualifier = document.createElement('small');
      qualifier.textContent = 'selecione um ou mais meses';
      monthLabel.replaceChildren(document.createTextNode(`${activeReport.monthLabel || (activeReport.system === 'sim' ? 'MÊS DO ÓBITO' : activeReport.system === 'sinasc' ? 'MÊS DO NASCIMENTO' : activeReport.remoteSource ? 'INÍCIO DOS SINTOMAS' : 'COMPETÊNCIA')} `), qualifier);
    }
    const monthHelp = document.querySelector('.setup-competency-help');
    if (monthHelp) monthHelp.textContent = activeReport.monthHelp || (activeReport.system === 'sim' ? 'O mês usa a data do óbito; dados recentes podem ser preliminares.' : activeReport.system === 'sinasc' ? 'O mês usa a data do nascimento. O ano recente pode estar em prévia ou ainda não ter todos os meses.' : activeReport.remoteSource ? 'O mês usa a data de início dos sintomas; o período atual pode ter dados parciais.' : 'As bases ausentes serão baixadas e processadas uma por vez.');
    const locationHelp = document.querySelector('.setup-primary-grid')?.closest('.setup-section')?.querySelector('.setup-section-heading span');
    if (locationHelp) locationHelp.textContent = activeReport.locationHelp || (activeReport.system === 'sinan' ? 'O recorte considera as unidades notificadoras cadastradas no município escolhido.' : activeReport.system === 'sim' ? 'O recorte considera os óbitos ocorridos no município escolhido.' : activeReport.system === 'sinasc' ? 'Escolha o município onde ocorreram os nascimentos.' : activeReport.system === 'srag' ? 'Escolha o município onde os casos residem.' : 'A UF define qual arquivo estadual será consultado.');
    $('predefinedIntroLabel').textContent = activeReport.introLabel;
    $('predefinedIntroTitle').textContent = activeReport.introTitle;
    $('predefinedIntroDescription').textContent = activeReport.introDescription;
    const tag = document.querySelector('.top-tag b');
    if (tag) tag.textContent = activeReport.systemLabel;
    const sourceTag = document.querySelector('.report-scope');
    if (sourceTag) {
      const label = activeReport.remoteSource ? `${activeReport.systemCode} · ARQUIVO OFICIAL` : 'DATASUS';
      sourceTag.textContent = label;
    }
    const sidebarSource = document.querySelector('.sidebar-foot strong');
    if (sidebarSource) sidebarSource.textContent = activeReport.systemLabel;
    const footerSource = document.querySelector('.page-footer > span:last-child');
    if (footerSource) footerSource.textContent = activeReport.remoteSource ? `Dados públicos · ${activeReport.systemCode}` : 'Dados públicos · DATASUS';
    const methodNote = $('reportMethodNote');
    if (methodNote) {
      const strong = document.createElement('strong');
      strong.textContent = activeReport.methodTitle;
      methodNote.replaceChildren(strong, document.createTextNode(activeReport.methodText));
    }
    const filterNote = $('reportFilterNote');
    if (filterNote) filterNote.textContent = activeReport.filterNote;
    return true;
  }
  function selectedFilters() {
    const municipalityCode=activeReport.fixedMunicipalityCode || municipalitySelect.value || '';
    const filters = { uf:selectedUf(), municipalityCode, municipalityName:municipalityCode === '150140' ? 'Belém' : municipalityCode ? selectedOptionText(municipalitySelect, '') : '' };
    for (const definition of Object.values(filterDefinitions)) {
      filters[definition.field] = [];
      filters[definition.nameField] = [];
    }
    for (const row of addedFilterRows.querySelectorAll('[data-filter-type]')) {
      const type = row.dataset.filterType;
      const definition = filterDefinitions[type];
      const select = row.querySelector('select');
      if (definition && select) {
        filters[definition.field] = [...select.selectedOptions].map((option) => option.value).filter(Boolean);
        filters[definition.nameField] = [...select.selectedOptions].filter((option) => option.value).map((option) => option.textContent || '');
      }
    }
    return filters;
  }

  async function loadReportDefaults(reportId = activeReport.id) {
    if (reportDefaults.has(reportId)) return reportDefaults.get(reportId);
    if (reportDefaultRequests.has(reportId)) return reportDefaultRequests.get(reportId);
    const request = api({ action:'report_defaults_get', report:reportId }).then((data) => {
      const defaults = data.defaults && typeof data.defaults === 'object' ? data.defaults : {};
      reportDefaults.set(reportId, defaults);
      return defaults;
    }).catch(() => {
      const defaults = {};
      reportDefaults.set(reportId, defaults);
      return defaults;
    }).finally(() => reportDefaultRequests.delete(reportId));
    reportDefaultRequests.set(reportId, request);
    return request;
  }

  function setupSettings() {
    const selected = selectedFilters();
    const filters = {};
    for (const definition of Object.values(filterDefinitions)) filters[definition.field] = selected[definition.field];
    // Only the additional filters are saved as the report default; state and municipality
    // always come from the current choice (start map or the setup fields).
    return { activeFilterTypes:[...activeFilterTypes], filters };
  }

  function setupPreference() {
    const saved = reportDefaults.get(activeReport.id)?.setup;
    if (!saved || typeof saved !== 'object') return null;
    const filters = {};
    for (const definition of Object.values(filterDefinitions)) filters[definition.field] = normalizeSelectedValues(saved.filters?.[definition.field]);
    // Defaults saved by older versions may still carry uf/municipalityCode; they are ignored.
    return {
      activeFilterTypes:(Array.isArray(saved.activeFilterTypes) ? saved.activeFilterTypes : []).filter((type) => filterDefinitions[type]),
      filters
    };
  }

  function updateSetupDefaultControls() {
    const saved = setupPreference();
    $('clearSetupDefault').hidden = !saved;
    const matches = saved && JSON.stringify(setupSettings()) === JSON.stringify(saved);
    $('saveSetupDefault').textContent = matches ? 'Padrão salvo' : saved ? 'Atualizar padrão' : 'Salvar filtros adicionais como padrão';
    if (!matches && $('setupDefaultStatus').textContent === 'Aplicado nas próximas consultas') $('setupDefaultStatus').textContent = 'Alterações ainda não salvas';
  }

  async function saveSetupDefault() {
    const button = $('saveSetupDefault');
    button.disabled = true;
    try {
      const data = await api({ action:'report_defaults_save', report:activeReport.id, scope:'setup', settings:setupSettings() });
      reportDefaults.set(activeReport.id, data.defaults || {});
      $('setupDefaultStatus').textContent = 'Aplicado nas próximas consultas';
      updateSetupDefaultControls();
    } catch (error) {
      $('setupDefaultStatus').textContent = error.message || 'Não foi possível salvar.';
    } finally { button.disabled = false; }
  }

  async function clearSetupDefault() {
    const button = $('clearSetupDefault');
    button.disabled = true;
    try {
      const data = await api({ action:'report_defaults_delete', report:activeReport.id, scope:'setup' });
      reportDefaults.set(activeReport.id, data.defaults || {});
      $('setupDefaultStatus').textContent = 'Padrão removido';
      updateSetupDefaultControls();
    } catch (error) {
      $('setupDefaultStatus').textContent = error.message || 'Não foi possível remover.';
    } finally { button.disabled = false; }
  }

  function applySetupPreference(fallbackUf = selectedUf()) {
    const saved = setupPreference();
    // The state chosen on the start map wins over the report's built-in default (Pará).
    // A saved report default only brings back the additional filters, never state or municipality.
    setUfOptions(activeReport.fixedUf || savedGlobalUf || activeReport.defaultUf || fallbackUf);
    activeFilterTypes = saved?.activeFilterTypes || [];
    const uf = selectedUf();
    const municipalityCode = activeReport.fixedMunicipalityCode
      || (savedGlobalUf === uf ? savedGlobalMunicipality : '')
      || (String(activeReport.defaultMunicipalityCode || '').startsWith(stateCodes[uf]) ? activeReport.defaultMunicipalityCode : '');
    return applyGlobalManagerPreference({ ...(saved?.filters || {}), ...(municipalityCode ? { municipalityCode } : {}) });
  }

  function updateScopeDescription() {
    const filters = selectedFilters();
    const months = selectedMonths();
    const year = Number(yearSelect.value);
    const parts = [months.length ? formatCompetencies(months, year) : '', stateNames[filters.uf] || filters.uf].filter(Boolean);
    if (filters.municipalityCode) parts.push(filters.municipalityName);
    const chosenFilters = Object.values(filterDefinitions).filter((definition) => filters[definition.field].length).map((definition) => `${definition.label}: ${summarizeSelectedNames(filters[definition.nameField])}`);
    parts.push(...chosenFilters);
    $('reportScopeDescription').textContent = `${parts.join(' · ')}${filters.municipalityCode || chosenFilters.length ? '' : ' · sem filtros adicionais'}`;
    updateSetupDefaultControls();
  }

  function setUfOptions(preferred = 'PA') {
    ufSelect.replaceChildren();
    const options=activeReport.fixedUf ? [[activeReport.fixedUf,stateNames[activeReport.fixedUf]]] : Object.entries(stateNames).sort((a, b) => a[1].localeCompare(b[1], 'pt-BR'));
    for (const [uf, name] of options) {
      ufSelect.add(new Option(`${name} · ${uf}`, uf));
    }
    ufSelect.value = activeReport.fixedUf || (Object.prototype.hasOwnProperty.call(stateNames, preferred) ? preferred : 'PA');
    ufSelect.disabled = Boolean(activeReport.fixedUf);
  }

  function setPageView(view, updateUrl = false) {
    const showReport = view === 'report';
    if (showReport) document.dispatchEvent(new Event('tabulasus:panel-open'));
    else document.dispatchEvent(new Event('tabulasus:panel-close'));
    catalogPanel.hidden = showReport;
    workspacePanel.hidden = !showReport;
    $('predefinedMain').classList.toggle('is-report-view', showReport);
    $('predefinedIntroLabel').textContent = showReport ? activeReport.introLabel : 'RELATÓRIOS PRÉ-DEFINIDOS';
    $('predefinedIntroTitle').textContent = showReport ? activeReport.introTitle : 'Tabulações prontas para consultar.';
    $('predefinedIntroDescription').textContent = showReport ? activeReport.introDescription : 'Escolha um relatório. Cada tabulação terá seu próprio recorte e filtros.';
    if (!showReport) {
      const tag = document.querySelector('.top-tag b'); if (tag) tag.textContent = 'Fontes oficiais';
      const sidebarSource = document.querySelector('.sidebar-foot strong'); if (sidebarSource) sidebarSource.textContent = 'Fontes oficiais';
      const footerSource = document.querySelector('.page-footer > span:last-child'); if (footerSource) footerSource.textContent = 'Dados públicos · fontes oficiais';
    }
    if (updateUrl) {
      const next = new URL(location.href);
      if (showReport) {
        next.search = '';
        next.searchParams.set('relatorio', activeReport.id);
        next.searchParams.set('uf', selectedUf());
      } else next.search = '';
      history.pushState({ report: showReport ? activeReport.id : null }, '', next);
    }
    window.scrollTo({ top: 0, behavior: 'instant' });
  }

  async function prepareReportControls(preferred = {}) {
    setAvailability('Preparando as opções desta tabulação…', 'loading');
    if (!reportControlsReady && !activeReport.remoteSource) {
      reportControlsReady = true;
      const reportId = activeReport.id;
      // Scanning the whole local DBC library can take a while. It is useful for
      // showing cached months, but must not hold the filter dialog or the
      // DATASUS lookup open.
      api({ action:'catalog' }, 18000).then((catalog) => {
        addLocalFiles(catalog.files);
        if (activeReport.id !== reportId) return;
        const local = localMonths(Number(yearSelect.value), selectedUf());
        if (!local.length) return;
        const visible = [...monthSelect.options].map((option) => Number(option.value)).filter((month) => month >= 1 && month <= 12);
        setMonthOptions([...new Set([...visible, ...local])], selectedMonths().length ? selectedMonths() : linkedMonths);
        setAvailability(`${local.length} competência(s) local(is) encontrada(s).`, 'good');
      }).catch(() => {});
    }
    await Promise.all([
      refreshCompetencies(Number(yearSelect.value), selectedMonths().length ? selectedMonths() : linkedMonths, selectedUf()),
      loadOptionalFilters(selectedUf(), preferred)
    ]);
    updateScopeDescription();
  }

  async function openReportSetup(preferred = selectedFilters()) {
    if (!setupDialog.open) setupDialog.showModal();
    $('setupDefaultStatus').textContent = '';
    $('saveSetupDefault').disabled = true;
    try { await prepareReportControls(preferred); }
    finally {
      $('saveSetupDefault').disabled = false;
      updateSetupDefaultControls();
    }
  }

  function returnToCatalog(updateUrl = true) {
    if (setupDialog.open) setupDialog.close();
    setPageView('catalog', updateUrl);
  }

  async function api(payload, timeoutMs = 30000) {
    const controller = new AbortController();
    const timer = timeoutMs ? setTimeout(() => controller.abort(), timeoutMs) : null;
    let response;
    let body;
    try {
      response = await fetch('api.php', {
        method: 'POST',
        credentials: 'same-origin',
        signal: controller.signal,
        headers: { 'Content-Type': 'application/json', 'X-SPPtab-CSRF': csrf },
        body: JSON.stringify(payload)
      });
      body = await response.text();
    } catch (error) {
      if (error?.name === 'AbortError') throw new Error('A consulta demorou mais que o esperado. Você pode tentar novamente.');
      throw new Error('Não foi possível falar com o TabulaSUS local. Confira se o aplicativo continua aberto.');
    } finally {
      if (timer) clearTimeout(timer);
    }
    let data;
    try { data = JSON.parse(body); }
    catch (_) { throw new Error(body.trim() || 'O serviço local respondeu sem dados. Atualize a página e tente novamente.'); }
    if (!response.ok || !data?.ok) throw new Error(data?.error || 'Não foi possível concluir a solicitação.');
    return data;
  }

  // Retry only status reads: a temporary disconnection must not restart a worker.
  async function reportJobStatus(action, jobId) {
    for (let attempt = 0; ; attempt += 1) {
      try { return await api({ action, job_id:jobId }, 30000); }
      catch (error) {
        if (attempt >= 4) throw error;
        await new Promise((resolve) => setTimeout(resolve, Math.min(5000, 1000 * (attempt + 1))));
      }
    }
  }

  async function downloadReportFile(payload) {
    let job = await api({ ...payload, action:'download_start' });
    if (!job.job_id) throw new Error('Não foi possível iniciar a transferência em segundo plano.');
    const jobId = job.job_id;
    while (true) {
      await new Promise((resolve) => setTimeout(resolve, 1200));
      job = await reportJobStatus('download_status', jobId);
      if (job.status === 'error') throw new Error(job.message || 'A transferência falhou. Tente novamente para retomar a consulta.');
      if (job.status === 'done') {
        if (!job.result?.ok) throw new Error('O arquivo baixado não foi confirmado.');
        return job.result;
      }
    }
  }

  function setAvailability(text, tone = '', retry = null) {
    availability.replaceChildren();
    availability.className = `report-availability${tone ? ` is-${tone}` : ''}`;
    if (tone === 'loading') {
      const mark = document.createElement('span');
      mark.className = 'report-availability-mark tile-motif';
      mark.setAttribute('aria-hidden', 'true');
      for (let i = 0; i < 5; i += 1) mark.append(document.createElement('i'));
      const label = document.createElement('span');
      label.textContent = text;
      availability.append(mark, label);
    } else {
      const label = document.createElement('span');
      label.textContent = text;
      availability.append(label);
      if (typeof retry === 'function') {
        const button = document.createElement('button');
        button.type = 'button';
        button.className = 'report-availability-retry';
        button.textContent = 'Tentar novamente';
        button.addEventListener('click', retry);
        availability.append(button);
      }
    }
  }

  function showNotice(text, tone = 'info') {
    notice.hidden = !text;
    notice.className = `report-notice${text ? ` is-${tone}` : ''}`;
    notice.textContent = text || '';
  }

  function showReportFailure(error) {
    const message = String(error?.message || error || 'O relatório não foi concluído. Confira a conexão e tente novamente.');
    setLoader(false);
    resultPanel.hidden = true;
    empty.hidden = false;
    $('reportEmpty').querySelector('strong').textContent = 'Não foi possível gerar o relatório';
    $('reportEmptyMessage').textContent = message;
    showNotice(message, 'error');
  }

  function setLoader(visible, title = '', description = '', percent = null, indeterminate = false) {
    loader.hidden = !visible;
    loader.setAttribute('aria-busy', visible ? 'true' : 'false');
    if (!visible) {
      downloadQueue.hidden = true;
      return;
    }
    stage.textContent = title;
    detail.textContent = description;
    const hasProgress = percent !== null && Number.isFinite(Number(percent));
    progress.hidden = !hasProgress && !indeterminate;
    progress.classList.toggle('is-indeterminate', Boolean(indeterminate));
    progressLabel.hidden = !hasProgress;
    if (hasProgress) {
      const value = Math.max(0, Math.min(100, Number(percent)));
      progressFill.style.width = `${value}%`;
      progressLabel.textContent = `${Math.round(value)}%`;
      progress.setAttribute('role', 'progressbar');
      progress.setAttribute('aria-valuenow', String(Math.round(value)));
    } else {
      progressFill.style.width = '';
      progress.removeAttribute('aria-valuenow');
    }
  }

  function downloadTaskKey(year, month, kind) {
    return `${year}-${month}-${kind}`;
  }

  function beginDownloadQueue(year, months, view) {
    downloadTasks.clear();
    downloadFiles.replaceChildren();
    downloadQueue.hidden = months.length < 2;
    if (downloadQueue.hidden) return;
    const { kinds } = reportKindsForView(view);
    for (const month of months) {
      for (const kind of kinds) {
        const row = document.createElement('div');
        row.className = 'report-download-file';
        row.dataset.status = 'pending';
        const name = document.createElement('span');
        name.className = 'report-download-file-name';
        name.textContent = `${kind} · ${monthNames[month - 1]} ${year}`;
        const state = document.createElement('span');
        state.className = 'report-download-file-state';
        state.textContent = 'Aguardando';
        row.append(name, state);
        downloadFiles.append(row);
        downloadTasks.set(downloadTaskKey(year, month, kind), { row, name, state });
      }
    }
    updateDownloadHeading();
  }

  function updateDownloadHeading() {
    if (downloadQueue.hidden) return;
    const tasks = [...downloadTasks.values()];
    const finished = tasks.filter(({ row }) => ['ready', 'reused', 'unavailable', 'error'].includes(row.dataset.status)).length;
    downloadHeading.textContent = `Arquivos conferidos: ${finished} de ${tasks.length} · transferência individual`;
  }

  function updateDownloadTask(year, month, kind, status, fileName = '') {
    const task = downloadTasks.get(downloadTaskKey(year, month, kind));
    if (!task) return;
    const labels = { reused:'Resultado reaproveitado', pending:'Aguardando', checking:'Localizando', downloading:'Baixando', ready:fileName ? 'Baixado' : 'Na base', unavailable:'Não publicado', error:'Falha' };
    task.row.dataset.status = status;
    task.state.textContent = labels[status] || status;
    if (fileName) task.name.title = fileName;
    updateDownloadHeading();
  }

  function localFor(year, month, uf = selectedUf()) {
    const wanted = `${activeReport.kind}${uf}${String(year).slice(-2)}${String(month).padStart(2, '0')}.dbc`.toUpperCase();
    return localForKind(year, month, uf, activeReport.kind, wanted);
  }

  function localForKind(year, month, uf, kind, wantedName = '') {
    const wanted = wantedName || `${kind}${uf}${String(year).slice(-2)}${String(month).padStart(2, '0')}.dbc`.toUpperCase();
    return [...localFiles.values()].find((file) => file.name?.toUpperCase() === wanted && file.system === activeReport.systemCode && file.kind === kind && String(file.uf || '').toUpperCase() === uf);
  }

  function addLocalFiles(files) {
    for (const file of files || []) {
      const system = String(file?.system || '').toUpperCase();
      const kind = String(file?.kind || '').toUpperCase();
      if (file?.path && file.name && Object.values(reportConfigurations).some((report) => report.systemCode === system && [report.kind, ...(report.requiredKinds || []), ...(report.optionalKinds || []), ...Object.values(report.kindsByView || {}).flat()].includes(kind)) && stateNames[String(file.uf || '').toUpperCase()]) localFiles.set(file.path, { ...file, system, kind, uf: String(file.uf).toUpperCase() });
    }
  }

  function setMonthOptions(months, preferred = []) {
    const valid = [...new Set(months.map(Number).filter((month) => month >= 1 && month <= 12))].sort((a, b) => a - b);
    monthSelect.replaceChildren();
    if (!valid.length) {
      monthSelect.add(new Option('Nenhuma competência disponível', ''));
      monthSelect.disabled = true;
      updateOpenButton();
      updateMonthPicker();
      return false;
    }
    const requested = allowedMonths((Array.isArray(preferred) ? preferred : [preferred]).map(Number).filter((month) => valid.includes(month)), Number(yearSelect.value), selectedUf());
    const chosen = requested.length ? requested : [valid[valid.length - 1]];
    for (const month of valid) {
      const option = new Option(monthNames[month - 1], String(month));
      option.selected = chosen.includes(month);
      monthSelect.add(option);
    }
    monthSelect.disabled = false;
    updateOpenButton();
    updateMonthPicker();
    return true;
  }

  function localMonths(year, uf = selectedUf()) {
    const kinds = activeReport.requiredKinds || [activeReport.kind];
    const monthsByKind = kinds.map((kind) => new Set([...localFiles.values()].filter((file) => file.system === activeReport.systemCode && file.kind === kind && Number(file.year) === Number(year) && String(file.uf || '').toUpperCase() === uf).map((file) => Number(file.month))));
    return [...(monthsByKind[0] || new Set())].filter((month) => monthsByKind.every((months) => months.has(month)));
  }

  async function refreshCompetencies(year, preferred = [], uf = selectedUf()) {
    const requestId = ++competencyRequest;
    if (activeReport.id === 'cnes-salas-imunizacao') {
      monthSelect.disabled = true;
      monthSelect.replaceChildren(new Option('Consultando competências do CNES…', ''));
      updateMonthPicker();
      openButton.disabled = true;
      setAvailability('Consultando as competências publicadas no CNES.', 'loading');
      try {
        const response = await api({ action:'predefined_filter_options', report:activeReport.id, uf, year:Number(year) }, 25000);
        if (requestId !== competencyRequest) return;
        const available = Array.isArray(response.months) ? response.months.map(Number).filter((month) => month >= 1 && month <= 12) : [];
        setMonthOptions(available, preferred);
        setAvailability(available.length ? `${available.length} competência(s) CNES publicada(s) para ${uf} em ${year}.` : `O CNES ainda não publicou arquivos de ${uf} para ${year}.`, available.length ? 'good' : '');
      } catch (error) {
        if (requestId !== competencyRequest) return;
        setMonthOptions([], []);
        setAvailability(error.message || 'Não foi possível consultar as competências do CNES.', 'error', () => refreshCompetencies(Number(yearSelect.value), selectedMonths(), selectedUf()));
      }
      return;
    }
    if (activeReport.remoteSource) {
      const now = new Date();
      const monthCount = year === now.getFullYear() && !activeReport.allMonthsAvailable ? now.getMonth() + 1 : 12;
      const allMonths = Array.from({ length:monthCount }, (_, index) => index + 1);
      const wanted = (Array.isArray(preferred) ? preferred : [preferred]).map(Number).filter((month) => allMonths.includes(month));
      const defaultMonth = year === now.getFullYear() ? Math.max(1, now.getMonth() - (activeReport.system === 'sinasc' ? 2 : 1)) : 12;
      setMonthOptions(allMonths, wanted.length ? wanted : [defaultMonth]);
      setAvailability(`Período disponível no ${activeReport.systemCode} · o arquivo anual oficial será consultado ao gerar o relatório.`, 'good');
      return;
    }
    const cachedMonths = localMonths(year, uf);
    const hasLocal = setMonthOptions(cachedMonths, preferred);
    if (hasLocal) setAvailability(`${cachedMonths.length} competência(s) de ${uf} já salva(s) neste computador.`, 'good');
    else {
      monthSelect.disabled = true;
      monthSelect.replaceChildren(new Option('Consultando DATASUS…', ''));
      updateMonthPicker();
      openButton.disabled = true;
      setAvailability('Consultando competências no DATASUS.', 'loading');
    }

    try {
      const response = await api({ action: 'competencies', system: activeReport.system, year: Number(year), uf }, 25000);
      if (requestId !== competencyRequest) return;
      const requiredKinds = activeReport.requiredKinds || [activeReport.kind];
      const availableFiles = (response.files || []).filter((file) => String(file.uf || '').toUpperCase() === uf);
      const monthsByKind = requiredKinds.map((kind) => new Set(availableFiles.filter((file) => file.kind === kind).map((file) => Number(file.month))));
      const reportMonths = [...(monthsByKind[0] || new Set())].filter((month) => monthsByKind.every((months) => months.has(month)));
      const merged = [...new Set([...cachedMonths, ...reportMonths])];
      const selected = (Array.isArray(preferred) ? preferred : [preferred]).map(Number).filter((month) => merged.includes(month));
      setMonthOptions(merged, selected);
      const localCount = new Set(cachedMonths).size;
      setAvailability(`${merged.length} competência(s) de ${uf} encontrada(s) · ${localCount} na biblioteca local. Os arquivos ausentes serão baixados um por vez.`, 'good');
    } catch (error) {
      if (requestId !== competencyRequest) return;
      const latestLocalMonths = localMonths(year, uf);
      if (latestLocalMonths.length) {
        const visible = [...monthSelect.options].map((option) => Number(option.value)).filter((month) => month >= 1 && month <= 12);
        setMonthOptions([...new Set([...visible, ...latestLocalMonths])], selectedMonths().length ? selectedMonths() : preferred);
        setAvailability(`${latestLocalMonths.length} competência(s) de ${uf} na biblioteca local · DATASUS indisponível no momento.`, '');
      }
      else {
        setMonthOptions([], 0);
        setAvailability(error.message || 'Não foi possível consultar as competências.', 'error', () => prepareReportControls(selectedFilters()));
      }
    }
  }

  function resetSelect(select, defaultLabel) {
    select.replaceChildren(new Option(defaultLabel, ''));
    select.value = '';
  }

  function refreshAddFilterOptions() {
    const selected = addFilterSelect.value;
    addFilterSelect.replaceChildren(new Option('Adicionar filtro opcional…', ''));
    for (const [type, definition] of Object.entries(filterDefinitions)) {
      if (!activeFilterTypes.includes(type)) addFilterSelect.add(new Option(definition.label, type));
    }
    addFilterSelect.disabled = !Object.keys(filterDefinitions).some((type) => !activeFilterTypes.includes(type));
    const addFilterField = addFilterSelect.closest('.setup-add-filter-field');
    if (addFilterField) addFilterField.hidden = Object.values(filterDefinitions).every((definition) => definition.parameter);
    if ([...addFilterSelect.options].some((option) => option.value === selected)) addFilterSelect.value = selected;
    else addFilterSelect.value = '';
  }

  function renderAdditionalFilterRows(preferred = {}) {
    addedFilterRows.replaceChildren();
    for (const type of activeFilterTypes) {
      const definition = filterDefinitions[type];
      if (!definition) continue;
      const row = document.createElement('div');
      row.className = 'setup-filter-row';
      row.dataset.filterType = type;
      const title = document.createElement('strong');
      title.textContent = definition.label;
      const source = document.createElement('small');
      source.className = 'setup-filter-source';
      source.textContent = definition.sourceLabel ? `Origem: ${definition.sourceLabel}` : '';
      const label = document.createElement('label');
      label.className = 'field';
      const caption = document.createElement('span');
      caption.textContent = 'CATEGORIAS · CTRL/⌘ + CLIQUE PARA VÁRIAS';
      const select = document.createElement('select');
      select.multiple = !definition.parameter;
      const categories = categoriesForFilter(type).slice();
      const preferredValues = normalizeSelectedValues(preferred[definition.field]);
      if (definition.parameter) {
        row.classList.add('setup-filter-parameter');
        caption.textContent = 'ESCOLHA UMA OPÇÃO';
        const chosen = categories.some((item) => item.value === preferredValues[0]) ? preferredValues[0] : (definition.defaultValue || categories[0]?.value || '');
        for (const item of categories) select.add(new Option(item.label, item.value, false, item.value === chosen));
        select.addEventListener('change', updateScopeDescription);
        label.append(caption, select);
        row.append(title, source, label);
        addedFilterRows.append(row);
        continue;
      }
      if (type === 'manager' && linkedManagerCode && preferredValues.includes(linkedManagerCode) && !categories.some((item) => String(item.value) === linkedManagerCode)) {
        const municipalityOption = [...municipalitySelect.options].find((option) => option.value === linkedManagerCode);
        const municipalityName = municipalityOption?.textContent || savedGlobalLocation?.municipalityName || '';
        const label = linkedManagerCode === linkedMunicipality
          ? `${linkedManagerCode} · Gestão municipal${municipalityName ? ` · ${municipalityName}` : ''}`
          : `${linkedManagerCode} · Gestor da produção`;
        categories.push({ value:linkedManagerCode, label });
      }
      select.size = Math.min(6, Math.max(2, categories.length));
      select.setAttribute('aria-label', `${definition.label}. Segure Ctrl no Windows ou Command no Mac para selecionar várias categorias.`);
      select.setAttribute('aria-describedby', 'reportFilterNote');
      if (type === 'professionalCbo' || definition.searchable) {
        const search = document.createElement('input');
        search.className = 'setup-filter-search';
        search.type = 'search';
        search.placeholder = definition.searchPlaceholder || (type === 'professionalCbo' ? 'Buscar pelo código ou nome do CBO…' : 'Buscar município pelo nome ou código…');
        search.autocomplete = 'off';
        search.setAttribute('aria-label', `Buscar ${definition.label.toLocaleLowerCase('pt-BR')}`);
        const selectedValues = new Set(preferredValues);
        const renderCboOptions = () => {
          const query = search.value.trim().normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLocaleLowerCase('pt-BR');
          const matches = categories.filter((item) => `${item.value} ${item.label}`.normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLocaleLowerCase('pt-BR').includes(query));
          const matchValues = new Set(matches.map((item) => item.value));
          const resultLimit = categories.length > 300 ? (query.length >= 2 ? 300 : 100) : categories.length;
          const visible = [...matches.slice(0, resultLimit), ...categories.filter((item) => selectedValues.has(item.value) && !matchValues.has(item.value))];
          select.replaceChildren(...visible.map((item) => new Option(item.label, item.value, false, selectedValues.has(item.value))));
          select.size = Math.min(6, Math.max(2, visible.length));
        };
        renderCboOptions();
        search.addEventListener('input', renderCboOptions);
        select.addEventListener('change', () => {
          const visibleValues = new Set([...select.options].map((option) => option.value));
          for (const value of visibleValues) selectedValues.delete(value);
          for (const option of select.selectedOptions) selectedValues.add(option.value);
          updateScopeDescription();
        });
        label.append(caption, search, select);
      } else {
        for (const item of categories) select.add(new Option(item.label, item.value));
        for (const option of select.options) option.selected = preferredValues.includes(option.value);
        select.addEventListener('change', updateScopeDescription);
        label.append(caption, select);
      }
      const remove = document.createElement('button');
      remove.className = 'setup-filter-remove';
      remove.type = 'button';
      remove.dataset.removeFilter = type;
      remove.textContent = 'Remover';
      row.append(title, source, label, remove);
      addedFilterRows.append(row);
    }
    refreshAddFilterOptions();
    updateScopeDescription();
  }

  async function loadOptionalFilters(uf, preferred = {}) {
    const requestId = ++filterRequest;
    setAvailability(activeReport.remoteSource ? 'Carregando municípios para a consulta…' : 'Carregando filtros da definição oficial…', 'loading');
    resetSelect(municipalitySelect, activeReport.municipalityPlaceholder || (activeReport.system === 'srag' ? 'Selecione um município de residência' : activeReport.system === 'sinasc' ? 'Selecione o município do nascimento' : activeReport.remoteSource ? 'Selecione um município notificante' : 'Todos os municípios'));
    const preferredMunicipality = String(preferred.municipalityCode || '');
    for (const [type, definition] of Object.entries(filterDefinitions).reverse()) {
      if (definition.parameter && !activeFilterTypes.includes(type)) activeFilterTypes.unshift(type);
    }
    for (const [type, definition] of Object.entries(filterDefinitions)) {
      if (normalizeSelectedValues(preferred[definition.field]).length && !activeFilterTypes.includes(type)) activeFilterTypes.push(type);
    }
    for (const type of Object.keys(filterDefinitions)) filterCategories[type] = [];
    refreshAddFilterOptions();
    municipalitySelect.disabled = Boolean(activeReport.fixedMunicipalityCode);
    const municipalityTask = api({ action: 'municipalities', uf }, 18000).then((data) => {
      if (requestId !== filterRequest) return;
      let options = (data.municipalities || []).map((item) => ({ value: String(item.code || ''), label: String(item.name || '') })).filter((item) => /^\d{6}$/.test(item.value) && item.value.startsWith(stateCodes[uf]) && item.label);
      if (activeReport.fixedMunicipalityCode) options=options.filter((item) => item.value === activeReport.fixedMunicipalityCode);
      for (const item of options) municipalitySelect.add(new Option(item.label, item.value));
      if (activeReport.system === 'sinasc') filterCategories.residenceMunicipality = options.map((item) => ({ value:item.value, label:`${item.label} · ${item.value}` }));
      if (activeReport.fixedMunicipalityCode && ![...municipalitySelect.options].some((option) => option.value === activeReport.fixedMunicipalityCode)) municipalitySelect.add(new Option('Belém · PA',activeReport.fixedMunicipalityCode));
      municipalitySelect.value = activeReport.fixedMunicipalityCode || ([...municipalitySelect.options].some((option) => option.value === preferredMunicipality) ? preferredMunicipality : '');
      municipalitySelect.disabled = Boolean(activeReport.fixedMunicipalityCode);
    }).catch(() => {
      if (requestId !== filterRequest) return;
      if (activeReport.fixedMunicipalityCode) {
        municipalitySelect.add(new Option('Belém · PA', activeReport.fixedMunicipalityCode));
        municipalitySelect.value = activeReport.fixedMunicipalityCode;
      }
      municipalitySelect.title = activeReport.remoteSource ? 'A lista de municípios não foi carregada. Confira a conexão e reabra o recorte.' : 'A lista de municípios não foi carregada. O relatório continua disponível para toda a UF.';
      if (activeReport.remoteSource && !activeReport.fixedMunicipalityCode) setAvailability('Não foi possível carregar a lista de municípios. Confira a conexão e tente novamente.', 'error', () => prepareReportControls(selectedFilters()));
    });
    if (activeReport.system === 'sinasc' || activeReport.system === 'sim' || activeReport.staticFilterOptions) {
      for (const [type, definition] of Object.entries(filterDefinitions)) if (definition.options) filterCategories[type] = definition.options.map(([value,label]) => ({ value,label }));
    }
    const simMunicipalityTask = ['sim-mortalidade','sim-mortalidade-infantil'].includes(activeReport.id) || activeReport.allMunicipalityFilters
      ? api({ action:'municipalities_all' }, 18000).then((data) => {
          if (requestId !== filterRequest) return;
          const municipalities = (data.municipalities || []).map((item) => ({ value:String(item.code || ''), label:`${String(item.name || '')} · ${String(item.code || '')}` })).filter((item) => /^\d{6}$/.test(item.value) && item.label.trim());
          if (activeReport.allMunicipalityFilters) for (const type of activeReport.allMunicipalityFilters) filterCategories[type] = municipalities;
          else if (activeReport.id === 'sim-mortalidade') {
            filterCategories.residenceMunicipality = municipalities;
            filterCategories.naturalityMunicipality = municipalities;
          } else filterCategories.occurrenceMunicipality = municipalities;
        }).catch(() => {
          if (requestId !== filterRequest) return;
          for (const type of ['residenceMunicipality','naturalityMunicipality','occurrenceMunicipality',...(activeReport.allMunicipalityFilters || [])]) if (filterDefinitions[type]) filterCategories[type] = [];
        })
      : Promise.resolve();
    const categoryTask = (activeReport.remoteSource && activeReport.system !== 'sinan' && activeReport.id !== 'sim-mortalidade-infantil' && !['sinasc-maternidades','pqavs-aplicacoes-estabelecimento'].includes(activeReport.id)) || !Object.values(filterDefinitions).some((definition) => definition.responseKey) ? Promise.resolve() : api({ action: 'predefined_filter_options', report:activeReport.id, uf }, 18000).then((data) => {
      if (requestId !== filterRequest) return;
      for (const [type, definition] of Object.entries(filterDefinitions)) if (definition.responseKey) filterCategories[type] = data[definition.responseKey] || [];
    }).catch(() => {
      if (requestId !== filterRequest) return;
      for (const [type, definition] of Object.entries(filterDefinitions)) if (definition.responseKey) filterCategories[type] = [];
    });
    await Promise.all([municipalityTask, categoryTask, simMunicipalityTask]);
    if (requestId === filterRequest) {
      renderAdditionalFilterRows(preferred);
      if (activeReport.remoteSource) {
        if (activeReport.availabilityText) setAvailability(activeReport.availabilityText, '');
        else if (activeReport.system === 'sinan') setAvailability('Unidades cadastradas no município · gestão e natureza jurídica do CNES são opcionais.', '');
        else if (activeReport.system === 'srag') setAvailability('Município de residência · escolha o mês do início dos sintomas.', '');
        else if (activeReport.system === 'sinasc') setAvailability('Município do nascimento · escolha o mês da ocorrência.', '');
        else if (activeReport.id === 'cnes-salas-imunizacao') setAvailability('Estrutura cadastrada por competência · gestão e vínculo SUS do arquivo mensal do CNES.', '');
        else setAvailability(activeReport.id === 'sim-mortalidade-infantil' ? 'Município de residência · filtros opcionais disponíveis · escolha o mês do óbito e do nascimento.' : 'Óbitos ocorridos no município · filtros opcionais disponíveis · escolha o mês da ocorrência.', '');
        updateOpenButton();
      }
    }
  }

  function updateOpenButton() {
    const hasMonths = selectedMonths().length > 0;
    const hasMunicipality = !activeReport.remoteSource || /^\d{6}$/.test(activeReport.fixedMunicipalityCode || municipalitySelect.value);
    openButton.disabled = !hasMonths || !hasMunicipality;
  }

  function formatNumber(value, decimals = 0) {
    const number = Number(value || 0);
    return number.toLocaleString('pt-BR', { minimumFractionDigits: decimals, maximumFractionDigits: decimals });
  }

  function scaledInteger(value, decimals) {
    const text = String(value ?? '0').trim();
    const match = text.match(/^([+-]?)(\d*)(?:\.(\d*))?$/);
    if (!match) return 0n;
    const places = Math.max(0, Number(decimals) || 0);
    const whole = match[2] || '0';
    const fraction = (match[3] || '').slice(0, places).padEnd(places, '0');
    const unsigned = BigInt(`${whole}${fraction}` || '0');
    return match[1] === '-' ? -unsigned : unsigned;
  }

  function formatScaled(value, decimals) {
    const places = Math.max(0, Number(decimals) || 0);
    const integer = typeof value === 'bigint' ? value : BigInt(value || 0);
    const negative = integer < 0n;
    const absolute = negative ? -integer : integer;
    const scale = 10n ** BigInt(places);
    const whole = places ? absolute / scale : absolute;
    const fraction = places ? String(absolute % scale).padStart(places, '0') : '';
    const grouped = new Intl.NumberFormat('pt-BR', { maximumFractionDigits: 0 }).format(whole);
    return `${negative ? '-' : ''}${grouped}${places ? `,${fraction}` : ''}`;
  }

  function buildCell(tag, text, className = '') {
    const cell = document.createElement(tag);
    if (className) cell.className = className;
    cell.textContent = text;
    return cell;
  }

  function tableColumns() {
    if (!activeResult) return [];
    const competenceColumn = { id:'competence', label:activeReport.competenceLabel || (activeReport.system === 'sim' ? 'MÊS DO ÓBITO' : activeReport.system === 'sinasc' ? 'MÊS DO NASCIMENTO' : activeReport.remoteSource ? 'MÊS DOS SINTOMAS' : 'Competência'), field:'competence', type:'text', sortField:'competence', filterable:true, sortable:true };
    if (activeReport.tableMode === 'flat' || activeReport.tableMode === 'occupancy') {
      const sourceColumns = activeResult.columns || [];
      const columns = sourceColumns.filter((column) => column.kind !== 'action').map((column) => ({ ...column, filterable:true, sortable:true }));
      const actions = sourceColumns.filter((column) => column.kind === 'action').map((column) => ({ ...column, filterable:false, sortable:false }));
      if (activeReport.id === 'sinan-saude-trabalhador') return [...columns, ...actions];
      return [...columns, competenceColumn, ...actions];
    }
    const summaryView = activeView === 'summary';
    let dimensions = summaryView ? [...(activeResult.summaryDimensions || [])] : [...(activeResult.detailDimensions || [{ id:'complexity', label:'Complexidade' }])];
    if (activeReport.id === 'sia-pa-producao' && !summaryView) {
      const extraDimensions = dimensions.filter((dimension) => !['complexity','financing'].includes(dimension.id));
      dimensions = [
        { id:'complexity', label:'Complexidade' },
        { id:'financing', label:'Financiamento (MAC/FAEC)' },
        ...extraDimensions
      ];
    }
    const columns = [{
      id:'primary', label:summaryView ? (activeResult.dimensionLabel || 'ESTABELECIMENTO') : (activeResult.dimensionLabel || 'PROCEDIMENTO · SIGTAP'),
      kind:'primary', primaryField:'label', secondaryField:'code', secondaryPrefix:activeResult.secondaryPrefix || (summaryView ? 'CNES ' : ''),
      type:'text', sortField:'label', filterFields:['label','code'], sticky:true, filterable:true, sortable:true
    }];
    for (const dimension of dimensions) columns.push({ id:`dimension:${dimension.id}`, label:dimension.label, field:dimension.id, type:'text', filterable:true, sortable:true });
    for (const [index, metric] of (activeResult.metrics || []).entries()) columns.push({ id:`metric:${metric.id}`, label:metric.label, metricId:metric.id, metricIndex:index, type:activeReport.id === 'sia-pa-procedimentos' && metric.id.startsWith('valor_') ? 'currency' : 'number', decimals:metric.decimals, filterable:true, sortable:true });
    columns.push(competenceColumn);
    if (summaryView) columns.push({ id:'action', label:'Detalhamento', kind:'action', filterable:false, sortable:false });
    return columns;
  }

  function tablePreferenceView() {
    return activeView;
  }

  function rawColumnValue(row, column) {
    if (column.metricId) {
      const index = column.metricIndex ?? (activeResult?.metrics || []).findIndex((item) => item.id === column.metricId);
      return row[column.metricId] ?? row.values?.[index] ?? '';
    }
    if (column.kind === 'primary') return row[column.primaryField] ?? '';
    return row[column.field] ?? '';
  }

  function columnFilterToken(row, column) {
    if (column.metricId) return String(rawColumnValue(row, column) ?? '').trim();
    const fields = column.filterFields || (column.primaryField ? [column.primaryField, column.secondaryField, column.tertiaryCodeField, column.tertiaryField] : [column.field]);
    return fields.filter(Boolean).map((field) => String(row[field] ?? '').trim()).filter(Boolean).join(' · ');
  }

  function columnDisplayValue(row, column) {
    if (column.metricId) {
      const raw = rawColumnValue(row, column);
      const formatted = formatNumber(raw, column.decimals);
      return column.type === 'currency' ? `R$ ${formatted}` : formatted;
    }
    if (column.type === 'percent') {
      const raw = rawColumnValue(row, column);
      return raw === '' || raw == null ? '(Vazio)' : `${formatNumber(raw, column.decimals)}%`;
    }
    const fields = column.filterFields || (column.primaryField ? [column.primaryField, column.secondaryField, column.tertiaryCodeField, column.tertiaryField] : [column.field]);
    const parts = fields.filter(Boolean).map((field) => String(row[field] ?? '').trim()).filter(Boolean);
    return parts.length ? parts.join(' · ') : '(Vazio)';
  }

  function tableSearchText(row, columns) {
    return columns.filter((column) => column.kind !== 'action').map((column) => columnDisplayValue(row, column)).join(' ').toLocaleLowerCase('pt-BR');
  }

  function pniFacilityValue(row, field) {
    if (field === 'establishment') return String(row.cnes || `nome:${row.establishmentName || ''}`);
    if (field === 'vaccine') return String(row.vaccineCode || row.vaccineName || '');
    return String(row[field] || (field === 'facilityNeighborhood' ? 'Não informado no CNES' : 'Não informado'));
  }

  function pniFacilityOptionLabel(row, field) {
    if (field === 'establishment') return `${row.establishmentName || 'Estabelecimento sem nome'}${row.cnes ? ` · CNES ${row.cnes}` : ''}`;
    if (field === 'vaccine') return `${row.vaccineCode ? `${row.vaccineCode} · ` : ''}${row.vaccineName || 'Vacina sem descrição'}`;
    return String(row[field] || (field === 'facilityNeighborhood' ? 'Não informado no CNES' : 'Não informado'));
  }

  function pniFacilityOptions(field) {
    const values = new Map();
    for (const row of allRows) {
      const value = pniFacilityValue(row, field);
      if (!value || values.has(value)) continue;
      values.set(value, pniFacilityOptionLabel(row, field));
    }
    const options = [...values].map(([value, label]) => ({ value, label }));
    if (field === 'ageGroup') {
      const order = ['0 a 4 anos','5 a 9 anos','10 a 14 anos','15 a 19 anos','20 a 29 anos','30 a 39 anos','40 a 49 anos','50 a 59 anos','60 a 69 anos','70 a 79 anos','80 anos ou mais','Não informada','Todas as idades · não discriminadas'];
      options.sort((a, b) => (order.indexOf(a.label) < 0 ? 999 : order.indexOf(a.label)) - (order.indexOf(b.label) < 0 ? 999 : order.indexOf(b.label)) || a.label.localeCompare(b.label, 'pt-BR'));
    } else options.sort((a, b) => a.label.localeCompare(b.label, 'pt-BR', { numeric:true, sensitivity:'base' }));
    return options;
  }

  function pniFacilitySelected(field, value) {
    const selected = pniFacilityFilterSelections.get(field);
    return !selected || selected.has(value);
  }

  function pniFacilityUpdateFilterSummary(details, field, options, available) {
    const count = details.querySelector('[data-pni-filter-count]');
    const selected = pniFacilityFilterSelections.get(field);
    if (!available) count.textContent = 'Indisponível';
    else if (!selected || selected.size >= options.length) count.textContent = 'Todos';
    else count.textContent = selected.size ? `${formatNumber(selected.size)} selecionado${selected.size === 1 ? '' : 's'}` : 'Nenhum';
  }

  function pniFacilityDrawOptions(details, definition) {
    const field = definition.id;
    const list = details.querySelector('[data-pni-filter-list]');
    const search = details.querySelector('[data-pni-filter-search]');
    const available = !definition.available || definition.available();
    const options = pniFacilityOptions(field);
    list.replaceChildren();
    if (!available) {
      list.append(buildCell('span', definition.unavailable || 'Esta informação não está disponível nesta competência.', 'pni-facility-filter-empty'));
      pniFacilityUpdateFilterSummary(details, field, options, false);
      return;
    }
    const query = String(search.value || '').trim().toLocaleLowerCase('pt-BR');
    const matches = query ? options.filter((option) => option.label.toLocaleLowerCase('pt-BR').includes(query)) : options;
    const shown = matches.slice(0, field === 'establishment' ? 100 : 140);
    if (!shown.length) list.append(buildCell('span', 'Nenhuma opção encontrada.', 'pni-facility-filter-empty'));
    for (const option of shown) {
      const label = document.createElement('label'); label.className = 'pni-facility-filter-option';
      const checkbox = document.createElement('input'); checkbox.type = 'checkbox'; checkbox.checked = pniFacilitySelected(field, option.value);
      checkbox.dataset.pniFilterOption = field; checkbox.value = option.value;
      label.append(checkbox, buildCell('span', option.label)); list.append(label);
    }
    if (matches.length > shown.length) list.append(buildCell('span', `Mostrando ${formatNumber(shown.length)} de ${formatNumber(matches.length)} opções. Pesquise para localizar outra.`, 'pni-facility-filter-empty'));
    pniFacilityUpdateFilterSummary(details, field, options, true);
  }

  function buildPniFacilityFilters() {
    const root = $('pniFacilityFilters');
    if (!root) return;
    root.replaceChildren();
    for (const definition of pniFacilityFilterDefinitions) {
      const details = document.createElement('details'); details.className = 'pni-facility-filter'; details.dataset.pniFilter = definition.id;
      const summary = document.createElement('summary');
      summary.append(buildCell('span', definition.label, 'pni-facility-filter-label'));
      summary.append(buildCell('span', '', 'pni-facility-filter-count')); summary.lastChild.dataset.pniFilterCount = 'true';
      const panel = document.createElement('div'); panel.className = 'pni-facility-filter-popover';
      const search = document.createElement('input'); search.type = 'search'; search.className = 'pni-facility-filter-search'; search.placeholder = 'Pesquisar opções'; search.setAttribute('aria-label', `Pesquisar ${definition.label.toLocaleLowerCase('pt-BR')}`); search.dataset.pniFilterSearch = definition.id;
      const actions = document.createElement('div'); actions.className = 'pni-facility-filter-actions';
      const selectAll = buildCell('button', 'Selecionar todos'); selectAll.type = 'button'; selectAll.dataset.pniFilterAction = 'all'; selectAll.dataset.pniFilterField = definition.id;
      const clear = buildCell('button', 'Desmarcar todos'); clear.type = 'button'; clear.dataset.pniFilterAction = 'none'; clear.dataset.pniFilterField = definition.id;
      actions.append(selectAll, clear);
      const list = document.createElement('div'); list.className = 'pni-facility-filter-list'; list.dataset.pniFilterList = 'true';
      panel.append(search, actions, list); details.append(summary, panel); root.append(details);
      pniFacilityDrawOptions(details, definition);
    }
    root.hidden = false;
    pniFacilityFilterKey = `${activeResult?.cachedAt || ''}:${activeResult?.facilityFormat || ''}:${allRows.length}`;
  }

  function pniFacilityFilteredRows() {
    const query = $('reportSearch').value.trim().toLocaleLowerCase('pt-BR');
    return allRows.filter((row) => {
      if (query && !`${row.establishmentName || ''} ${row.cnes || ''}`.toLocaleLowerCase('pt-BR').includes(query)) return false;
      for (const definition of pniFacilityFilterDefinitions) {
        const selected = pniFacilityFilterSelections.get(definition.id);
        if (selected && !selected.has(pniFacilityValue(row, definition.id))) return false;
      }
      return true;
    });
  }

  function pniFacilityMatrixData(rows) {
    const vaccines = new Map();
    for (const row of rows) {
      const key = pniFacilityValue(row, 'vaccine');
      const vaccine = vaccines.get(key) || { key, code:String(row.vaccineCode || ''), name:String(row.vaccineName || 'Vacina sem descrição'), total:0 };
      vaccine.total += Math.max(0, Number(row.doses) || 0);
      vaccines.set(key, vaccine);
    }
    const facilities = new Map();
    for (const row of rows) {
      const key = String(row.cnes || `nome:${row.establishmentName || ''}`);
      let facility = facilities.get(key);
      if (!facility) {
        facility = { key, cnes:String(row.cnes || ''), name:String(row.establishmentName || 'Estabelecimento sem nome'), neighborhood:String(row.facilityNeighborhood || ''), managementName:String(row.cnesManagementName || ''), total:0, dosesByVaccine:new Map() };
        facilities.set(key, facility);
      }
      const vaccineKey = pniFacilityValue(row, 'vaccine');
      const doses = Math.max(0, Number(row.doses) || 0);
      facility.total += doses;
      facility.dosesByVaccine.set(vaccineKey, (facility.dosesByVaccine.get(vaccineKey) || 0) + doses);
      if (!facility.neighborhood && row.facilityNeighborhood) facility.neighborhood = row.facilityNeighborhood;
      if (!facility.managementName && row.cnesManagementName) facility.managementName = row.cnesManagementName;
    }
    const sortedVaccines = [...vaccines.values()].sort((a, b) => b.total - a.total || a.name.localeCompare(b.name, 'pt-BR', { numeric:true, sensitivity:'base' }));
    const sortedFacilities = [...facilities.values()].sort((a, b) => b.total - a.total || a.name.localeCompare(b.name, 'pt-BR', { sensitivity:'base' }));
    return { vaccines:sortedVaccines, facilities:sortedFacilities };
  }

  function pniFacilityHeatColor(ratio) {
    const low = [238, 247, 240], high = [79, 187, 119];
    const amount = Math.min(1, Math.max(0, Math.sqrt(ratio)));
    return `rgb(${low.map((channel, index) => Math.round(channel + (high[index] - channel) * amount)).join(',')})`;
  }

  function renderPniFacilityMatrix(rows, preparedData = null) {
    const data = preparedData || pniFacilityMatrixData(rows);
    const header = $('pniFacilityMatrixHeader'); header.replaceChildren();
    header.append(buildCell('th', 'ESTABELECIMENTO / CNES'));
    for (const vaccine of data.vaccines) {
      const th = document.createElement('th'); th.append(buildCell('span', vaccine.name));
      if (vaccine.code) th.append(buildCell('small', vaccine.code, 'pni-facility-vaccine-code'));
      header.append(th);
    }
    const pageCount = Math.max(1, Math.ceil(data.facilities.length / tablePageSize));
    tablePage = Math.min(Math.max(1, tablePage), pageCount);
    const pageFacilities = data.facilities.slice((tablePage - 1) * tablePageSize, tablePage * tablePageSize);
    const maxima = new Map(data.vaccines.map((vaccine) => [vaccine.key, data.facilities.reduce((maximum, facility) => Math.max(maximum, facility.dosesByVaccine.get(vaccine.key) || 0), 0)]));
    const body = $('pniFacilityMatrixRows'); body.replaceChildren();
    for (const facility of pageFacilities) {
      const tr = document.createElement('tr');
      const unitCell = document.createElement('td');
      unitCell.append(buildCell('span', facility.name, 'pni-facility-establishment'));
      const meta = [facility.cnes ? `CNES ${facility.cnes}` : '', facility.managementName && facility.managementName !== 'Gestão não consultada' ? facility.managementName : '', facility.neighborhood && facility.neighborhood !== 'Não informado no CNES' ? `Bairro · ${facility.neighborhood}` : ''].filter(Boolean).join(' · ');
      if (meta) unitCell.append(buildCell('small', meta, 'pni-facility-establishment-meta'));
      tr.append(unitCell);
      for (const vaccine of data.vaccines) {
        const amount = facility.dosesByVaccine.get(vaccine.key) || 0;
        const td = buildCell('td', amount ? formatNumber(amount) : '—', 'pni-facility-dose-cell');
        if (amount) {
          const ratio = maxima.get(vaccine.key) ? amount / maxima.get(vaccine.key) : 0;
          td.style.backgroundColor = pniFacilityHeatColor(ratio);
          td.style.color = '#173d2a';
        } else td.classList.add('pni-facility-zero');
        td.title = `${facility.name} · ${vaccine.name}: ${formatNumber(amount)} dose(s)`;
        tr.append(td);
      }
      body.append(tr);
    }
    if (!data.facilities.length) {
      const tr = document.createElement('tr');
      tr.append(buildCell('td', 'Nenhum estabelecimento corresponde aos filtros selecionados.', 'pni-facility-matrix-empty'));
      const spacer = document.createElement('td'); spacer.colSpan = data.vaccines.length; tr.append(spacer); body.append(tr);
    }
    const foot = $('pniFacilityMatrixTotals'); foot.replaceChildren();
    foot.append(buildCell('td', 'TOTAL DO RECORTE'));
    for (const vaccine of data.vaccines) {
      const total = data.facilities.reduce((sum, facility) => sum + (facility.dosesByVaccine.get(vaccine.key) || 0), 0);
      foot.append(buildCell('td', total ? formatNumber(total) : '—'));
    }
    const totalDoses = rows.reduce((sum, row) => sum + (Number(row.doses) || 0), 0);
    $('pniFacilityMatrixSummary').textContent = `${formatNumber(data.facilities.length)} unidade(s) · ${formatNumber(data.vaccines.length)} vacina(s) · ${formatNumber(totalDoses)} doses no recorte`;
    $('reportCount').textContent = formatNumber(data.facilities.length);
    $('reportTableHint').textContent = `${formatNumber(data.facilities.length)} unidades · ${formatNumber(data.vaccines.length)} vacinas · totais atualizados pelos filtros`;
    renderTablePagination(data.facilities.length, pageCount);
    return data;
  }

  function rowsMatchingFilters(exceptColumn = '') {
    const query = $('reportSearch').value.trim().toLocaleLowerCase('pt-BR');
    const columns = tableColumns();
    return allRows.filter((row) => {
      if (query && !tableSearchText(row, columns).includes(query)) return false;
      for (const [columnId, excluded] of columnFilters) {
        if (!excluded.size || columnId === exceptColumn) continue;
        const column = columns.find((item) => item.id === columnId);
        if (column && excluded.has(columnFilterToken(row, column))) return false;
      }
      return true;
    });
  }

  function compareColumnValues(left, right, column) {
    const a = rawColumnValue(left, column);
    const b = rawColumnValue(right, column);
    if (column.type === 'number' || column.type === 'currency' || column.type === 'percent') {
      const decimals = Number(column.decimals) || 0;
      const aValue = scaledInteger(a, decimals);
      const bValue = scaledInteger(b, decimals);
      return aValue < bValue ? -1 : aValue > bValue ? 1 : 0;
    }
    const field = column.sortField;
    const aValue = String(field ? left[field] ?? '' : a ?? '').trim();
    const bValue = String(field ? right[field] ?? '' : b ?? '').trim();
    return aValue.localeCompare(bValue, 'pt-BR', { numeric:true, sensitivity:'base' });
  }

  function visibleRows() {
    if (activeReport.id === 'pqavs-aplicacoes-estabelecimento') return pniFacilityFilteredRows();
    let rows = rowsMatchingFilters();
    if (sortState) {
      const column = tableColumns().find((item) => item.id === sortState.columnId);
      if (column) rows = [...rows].sort((a, b) => compareColumnValues(a, b, column) * (sortState.direction === 'desc' ? -1 : 1));
    }
    return rows;
  }

  function totalsFor(rows, metrics) {
    return metrics.map((metric, index) => rows.reduce((sum, row) => sum + scaledInteger(row[metric.id] ?? row.values?.[index], metric.decimals), 0n));
  }

  function renderKpis(rows, totals, metrics) {
    const box = $('reportKpis');
    box.replaceChildren();
    const qtyIndex = metrics.findIndex((metric) => metric.id === activeReport.countMetric);
    const valueIndex = metrics.findIndex((metric) => metric.id === activeReport.valueMetric);
    let cards;
    if (activeReport.id === 'pqavs-aplicacoes-estabelecimento') {
      if (!activeResult.facilityDataPublished || activeResult.facilityCompatible === false) {
        cards = [['UNIDADES COM REGISTRO', '—'], ['DOSES REGISTRADAS', '—'], ['DOSES DE ESQUEMAS DO INDICADOR 4', '—']];
      } else {
        const doses = rows.reduce((sum, row) => sum + (Number(row.doses) || 0), 0);
        const indicatorDoses = rows.reduce((sum, row) => sum + (row.indicator4 === 'Sim' ? Number(row.doses) || 0 : 0), 0);
        const units = new Set(rows.map((row) => String(row.cnes || `nome:${row.establishmentName || ''}`)).filter(Boolean)).size;
        cards = [
          ['UNIDADES COM APLICAÇÕES', formatNumber(units)],
          ['DOSES APLICADAS', formatNumber(doses)],
          ['ESQUEMA PQA-VS · ATÉ 1 ANO', activeResult.facilityAgeAvailable ? formatNumber(indicatorDoses) : '—']
        ];
      }
    } else if (activeReport.id === 'sim-mortalidade-infantil') {
      const sum = (field) => rows.reduce((total, row) => total + (Number(row[field]) || 0), 0);
      const births = Number(activeResult.births) || 0;
      const completeYear = activeMonths.length === 12 && activeYear < new Date().getFullYear() && births > 0;
      cards = [
        ['ÓBITOS < 1 ANO', formatNumber(sum('deaths'))],
        ['0 A 6 DIAS', formatNumber(sum('early'))],
        ['7 A 27 DIAS', formatNumber(sum('late'))],
        ['28 A 364 DIAS', formatNumber(sum('post'))],
        ['NASCIDOS VIVOS NO PERÍODO', formatNumber(births)],
        ['TAXA ANUAL BRUTA · POR MIL', completeYear && !activeResult.hasFilters && rows.length === allRows.length ? formatNumber(sum('deaths') * 1000 / births, 1) : '—']
      ];
    } else if (activeReport.system === 'sinasc') {
      if (activeView === 'detail') {
        cards = [
          ['NASCIDOS VIVOS', { value:rows.length }],
          ['NASCIDOS POR CESÁREA', { value:rows.filter((row) => row.delivery === 'Cesárea').length }],
          ['PREMATUROS', { value:rows.reduce((sum, row) => sum + (Number(row.isPremature) || 0), 0) }],
          ['BAIXO PESO', { value:rows.reduce((sum, row) => sum + (Number(row.isLowWeight) || 0), 0) }]
        ];
      } else {
        const sum = (field) => rows.reduce((total, row) => total + (Number(row[field]) || 0), 0);
        const share = (numerator, denominator) => denominator ? { value:Math.round(numerator * 1000 / denominator) / 10, decimals:1, suffix:'%' } : { text:'—' };
        cards = [
          ['NASCIDOS VIVOS', { value:sum('births') }],
          ['UNIDADES COM REGISTROS', { value:new Set(rows.map((row) => row.cnes).filter(Boolean)).size }],
          ['NASCIDOS POR CESÁREA · TIPO INFORMADO', share(sum('cesarean'), sum('deliveryKnown'))],
          ['BAIXO PESO · PESOS INFORMADOS', share(sum('lowWeight'), sum('weightKnown'))]
        ];
      }
    } else if (activeResult.kpis) {
      cards = activeResult.kpis.map((item) => [item.label, item.value]);
    } else if (activeReport.id === 'sih-rd-fluxo') {
      const outside = rows.reduce((sum, row) => sum + (row.outsideDestination ? Number(row.aihCount) || 0 : 0), 0);
      const origins = new Set(rows.filter((row) => row.flowType !== 'Residência ignorada ou exterior').map((row) => String(row.originCode || '')).filter(Boolean)).size;
      cards = [
        ['AIHs processadas', qtyIndex >= 0 ? formatScaled(totals[qtyIndex], metrics[qtyIndex].decimals) : '—'],
        ['AIHs de fora do município', formatNumber(outside)],
        ['Municípios de residência', formatNumber(origins)],
        ['Valor total das AIHs', valueIndex >= 0 ? `R$ ${formatScaled(totals[valueIndex], metrics[valueIndex].decimals)}` : '—']
      ];
    } else if (activeReport.tableMode === 'flat') {
      const aihCount = new Set(rows.map((row) => String(row.aih || '')).filter(Boolean)).size;
      cards = [
        ['AIHs', formatNumber(aihCount)],
        [activeReport.countLabel, qtyIndex >= 0 ? formatScaled(totals[qtyIndex], metrics[qtyIndex].decimals) : '—'],
        [activeReport.valueLabel, valueIndex >= 0 ? `R$ ${formatScaled(totals[valueIndex], metrics[valueIndex].decimals)}` : '—']
      ];
    } else {
      cards = [
        [activeView === 'summary' ? (activeReport.summaryCountLabel || 'ESTABELECIMENTOS') : activeReport.detailCountLabel, formatNumber((activeView === 'summary' ? activeReport.summaryCountUniqueField : activeReport.detailCountUniqueField) ? new Set(rows.map((row) => String(row[(activeView === 'summary' ? activeReport.summaryCountUniqueField : activeReport.detailCountUniqueField)] || '')).filter(Boolean)).size : rows.length)],
        [activeReport.countLabel, qtyIndex >= 0 ? formatScaled(totals[qtyIndex], metrics[qtyIndex].decimals) : '—'],
        [activeReport.valueLabel, valueIndex >= 0 ? `R$ ${formatScaled(totals[valueIndex], metrics[valueIndex].decimals)}` : '—']
      ];
    }
    for (const [label, value] of cards) {
      const card = document.createElement('div'); card.className = 'report-kpi';
      const formatted = activeResult.kpis && value && typeof value === 'object'
        ? (value.text || `${value.prefix || ''}${formatNumber(value.value, value.decimals || 0)}${value.suffix || ''}`)
        : value;
      card.append(buildCell('span', label), buildCell('strong', formatted)); box.append(card);
    }
    renderFlowInsight(rows);
  }

  function renderFlowInsight(rows) {
    const panel = $('flowOriginInsight');
    if (!panel) return;
    const visible = activeReport.id === 'sih-rd-fluxo' && activeView === 'summary';
    panel.hidden = !visible;
    if (!visible) return;
    const selectedMunicipality = String(activeResult?.municipalityCode || '').replace(/\D/g, '').slice(0, 6);
    const focusCode = selectedMunicipality || (activeResult?.uf === 'PA' ? '150140' : '');
    if (!focusCode) { panel.hidden = true; return; }
    const focusName = selectedMunicipality
      ? (activeResult?.municipality && activeResult.municipality !== 'Todos os municípios' ? activeResult.municipality : `Município ${selectedMunicipality}`)
      : 'Belém';
    let identifiedResidenceTotal = 0;
    let focusResidenceCount = 0;
    for (const row of rows) {
      const count = Math.max(0, Number(row.aihCount) || 0);
      if (!count) continue;
      const residence = String(row.originCode || '').replace(/\D/g, '').slice(0, 6);
      const flowType = String(row.flowType || '');
      if (!/^\d{6}$/.test(residence) || residence === '000000' || residence === '999999' || flowType === 'Residência ignorada ou exterior' || flowType === 'Origem não classificada') continue;
      identifiedResidenceTotal += count;
      if (residence === focusCode) focusResidenceCount += count;
    }
    const otherMunicipalityCount = identifiedResidenceTotal - focusResidenceCount;
    const share = (value) => `${formatNumber(identifiedResidenceTotal ? value * 100 / identifiedResidenceTotal : 0, 1)}%`;
    $('flowOriginLabel').textContent = `Moradores de ${focusName}`;
    $('flowOtherOriginLabel').textContent = 'Moradores de outros municípios';
    $('flowOriginValue').textContent = share(focusResidenceCount);
    $('flowOtherOriginValue').textContent = share(otherMunicipalityCount);
    $('flowOriginCount').textContent = `MUNIC_RES · ${formatNumber(focusResidenceCount)} de ${formatNumber(identifiedResidenceTotal)} AIHs`;
    $('flowOtherOriginCount').textContent = `MUNIC_RES · ${formatNumber(otherMunicipalityCount)} de ${formatNumber(identifiedResidenceTotal)} AIHs`;
    $('flowInsightNote').textContent = identifiedResidenceTotal
      ? (selectedMunicipality ? `Entre AIHs destinadas a ${focusName}, com residência identificada.` : 'Entre AIHs do recorte com município de residência identificado.')
      : 'Nenhuma residência identificada neste recorte.';
  }

  function renderTableCell(row, column, firstColumn = false) {
    if (column.kind === 'action') {
      const action = document.createElement('td'); action.className = 'report-action-cell';
      if (activeReport.id === 'sinan-saude-trabalhador' && row.available === false) { action.textContent = '—'; return action; }
      const button = document.createElement('button'); button.type = 'button'; button.className = 'report-detail-button';
      button.dataset.month = String(row._competenceMonth || activeMonth || '');
      button.dataset.year = String(row._competenceYear || activeYear || '');
      if (column.actionType === 'services') { button.dataset.aih = row.aih; button.dataset.cnes = row.cnes || activeCnes; button.dataset.action = 'services'; button.textContent = 'Serviços →'; }
      else if (column.actionType === 'flow-detail') { button.dataset.cnes = row.cnes || ''; button.dataset.originCode = row.originCode || ''; button.dataset.destinationCode = row.destinationCode || ''; button.dataset.action = 'flow-detail'; button.textContent = column.actionLabel || 'Detalhar →'; }
      else if (column.actionType === 'sinan-workhealth-detail') { button.dataset.cnes = row.agravoCode || ''; button.dataset.action = 'sinan-workhealth-detail'; button.textContent = column.actionLabel || 'Detalhar →'; }
      else if (column.actionType === 'sinan-detail') { button.dataset.cnes = row.unitCode || ''; button.dataset.action = 'sinan-detail'; button.textContent = column.actionLabel || 'Detalhar →'; }
      else if (column.actionType === 'sim-detail') { button.dataset.cnes = String(row.week || ''); button.dataset.week = String(row.week || ''); button.dataset.cause = String(row.causeCode || ''); button.dataset.action = 'sim-detail'; button.textContent = column.actionLabel || 'Detalhar →'; }
      else { button.dataset.cnes = row.code || row.cnes; button.dataset.action = 'detail'; button.textContent = column.actionLabel || 'Detalhar →'; }
      action.append(button); return action;
    }
    const cell = document.createElement('td');
    cell.classList.add(column.metricId || ['number','currency','percent'].includes(column.type) ? 'report-number-column' : 'report-text-column');
    if (column.id === 'dimension:rejectionReason' || column.field === 'rejectionReason') cell.classList.add('report-rejection-reason-column');
    if (column.id === 'dimension:complexity') cell.classList.add('report-complexity-column');
    if (column.id === 'dimension:financing') cell.classList.add('report-financing-column');
    if (column.id === 'dimension:origin') cell.classList.add('report-origin-type-column');
    if (column.id === 'dimension:residence') cell.classList.add('report-residence-column');
    if (column.id === 'specialty') cell.classList.add('report-bed-specialty-column');
    if (column.id === 'procedure' && activeReport.tableMode === 'occupancy') cell.classList.add('report-bed-procedure-column');
    if (firstColumn || column.sticky) cell.classList.add('primary-cell');
    if (column.metricId) {
      if (activeReport.id === 'sinan-saude-trabalhador' && row.available === false) { cell.textContent = '—'; cell.title = row.sourceStatus || 'Base indisponível'; return cell; }
      const formatted = formatNumber(rawColumnValue(row, column), column.decimals);
      cell.textContent = column.type === 'currency' ? `R$ ${formatted}` : formatted;
      return cell;
    }
    if (column.type === 'number' || column.type === 'currency' || column.type === 'percent') {
      const raw = rawColumnValue(row, column);
      if (raw === '' || raw == null) { cell.textContent = 'Não disponível'; return cell; }
      const formatted = formatNumber(raw, column.decimals);
      const value = column.type === 'currency' ? `R$ ${formatted}` : column.type === 'percent' ? `${formatted}%` : formatted;
      if (column.secondaryField && row[column.secondaryField] != null) {
        const stack = document.createElement('span'); stack.className = 'report-cell-stack';
        stack.append(buildCell('span', value, 'report-primary-label'));
        stack.append(buildCell('small', `${column.secondaryPrefix || ''}${formatNumber(row[column.secondaryField], 0)}`, 'report-primary-code'));
        cell.append(stack);
      } else cell.textContent = value;
      return cell;
    }
    if (column.kind === 'primary') {
      cell.append(buildCell('span', row[column.primaryField] || 'Descrição não disponível', 'report-primary-label'));
      const secondary = row[column.secondaryField] || '';
      const label = column.secondaryPrefix ? `${column.secondaryPrefix}${secondary}` : secondary;
      if (label && label !== row[column.primaryField]) cell.append(buildCell('span', label, 'report-primary-code'));
      return cell;
    }
    if (column.primaryField) {
      const stack = document.createElement('span'); stack.className = 'report-cell-stack';
      const main = String(row[column.primaryField] || '').trim();
      stack.append(buildCell('span', main || 'Não informado', 'report-primary-label'));
      if (column.secondaryField && row[column.secondaryField]) stack.append(buildCell('small', `${column.secondaryPrefix || ''}${row[column.secondaryField]}`, 'report-primary-code'));
      if (column.tertiaryCodeField || column.tertiaryField) {
        const code = String(column.tertiaryCodeField ? row[column.tertiaryCodeField] || '' : '').trim();
        const label = String(column.tertiaryField ? row[column.tertiaryField] || '' : '').trim();
        const third = [code ? `${column.tertiaryPrefix || ''}${code}` : '', label].filter(Boolean).join(' · ');
        if (third) stack.append(buildCell('small', third, 'report-primary-code'));
      }
      cell.append(stack);
      return cell;
    }
    if (column.field === 'rejectionReason') {
      const values = Array.isArray(row.rejectionReasonItems) && row.rejectionReasonItems.length
        ? row.rejectionReasonItems
        : String(row.rejectionReason || 'Motivo não disponível no SIH/ER').split(' · ');
      const list = document.createElement('ul'); list.className = 'report-rejection-reason-list';
      for (const value of values) list.append(buildCell('li', value));
      cell.append(list);
      return cell;
    }
    cell.textContent = String(row[column.field] || 'Não informado');
    return cell;
  }

  function renderHeader(columns) {
    const header = $('reportHeader'); header.replaceChildren();
    for (const column of columns) {
      const th = document.createElement('th');
      if (column.kind !== 'action') th.classList.add(column.metricId || ['number','currency','percent'].includes(column.type) ? 'report-number-column' : 'report-text-column');
      if (column.id === 'dimension:rejectionReason' || column.field === 'rejectionReason') th.classList.add('report-rejection-reason-column');
      if (column.id === 'dimension:complexity') th.classList.add('report-complexity-column');
      if (column.id === 'dimension:financing') th.classList.add('report-financing-column');
      if (column.id === 'dimension:origin') th.classList.add('report-origin-type-column');
      if (column.id === 'dimension:residence') th.classList.add('report-residence-column');
      if (column.id === 'specialty') th.classList.add('report-bed-specialty-column');
      if (column.id === 'procedure' && activeReport.tableMode === 'occupancy') th.classList.add('report-bed-procedure-column');
      if (column.sticky || columns[0] === column) th.classList.add('primary-cell');
      if (column.kind === 'action') { th.classList.add('report-action-cell'); th.textContent = column.label; header.append(th); continue; }
      const wrap = document.createElement('span'); wrap.className = 'report-column-head';
      const label = buildCell('span', column.label);
      if (sortState?.columnId === column.id) label.append(document.createTextNode(sortState.direction === 'desc' ? ' ↓' : ' ↑'));
      wrap.append(label);
      const button = document.createElement('button'); button.type = 'button'; button.className = `report-column-menu-trigger${columnFilters.has(column.id) ? ' is-filtered' : ''}`;
      button.dataset.columnFilter = column.id; button.setAttribute('aria-label', `Filtrar e ordenar ${column.label}`); button.title = 'Filtrar e ordenar'; button.textContent = columnFilters.has(column.id) ? '▼•' : '▼';
      wrap.append(button); th.append(wrap); header.append(th);
    }
  }

  function renderTable() {
    if (!activeResult) return;
    const pniEstablishments = activeReport.id === 'pqavs-aplicacoes-estabelecimento';
    const pniFilters = $('pniFacilityFilters');
    const pniMatrix = $('pniFacilityMatrix');
    resultPanel.classList.toggle('is-flat-report', activeReport.tableMode === 'flat');
    resultPanel.classList.toggle('is-professional-report', activeReport.id === 'sih-sp-profissionais');
    resultPanel.classList.toggle('is-flow-report', activeReport.id === 'sih-rd-fluxo');
    resultPanel.classList.toggle('is-flow-detail', activeReport.id === 'sih-rd-fluxo' && activeView === 'detail');
    resultPanel.classList.toggle('is-bed-occupancy-report', activeReport.tableMode === 'occupancy');
    resultPanel.classList.toggle('is-sia-detail-report', activeReport.id === 'sia-pa-producao' && activeView === 'detail');
    resultPanel.classList.toggle('is-sinan-report', activeReport.system === 'sinan');
    resultPanel.classList.toggle('is-sinan-detail', activeReport.system === 'sinan' && activeView === 'detail');
    resultPanel.classList.toggle('is-sinan-workhealth-detail', activeReport.id === 'sinan-saude-trabalhador' && activeView === 'detail');
    resultPanel.classList.toggle('is-surveillance-full', activeView === 'full' && ['sinan','sim','srag','sinasc'].includes(activeReport.system));
    resultPanel.classList.toggle('is-sinasc-report', activeReport.system === 'sinasc');
    resultPanel.classList.toggle('is-infant-report', activeReport.id === 'sim-mortalidade-infantil');
    resultPanel.classList.toggle('is-sinasc-detail', activeReport.system === 'sinasc' && activeView === 'detail');
    resultPanel.classList.toggle('is-pni-facility-report', pniEstablishments);
    const rows = visibleRows();
    if (pniEstablishments) {
      const key = `${activeResult?.cachedAt || ''}:${activeResult?.facilityFormat || ''}:${allRows.length}`;
      if (!pniFilters.children.length || pniFacilityFilterKey !== key) buildPniFacilityFilters();
      pniFilters.hidden = false;
      pniMatrix.hidden = false;
      const methodNote = $('reportMethodNote');
      const strong = document.createElement('strong'); strong.textContent = 'Como interpretar esta visão:';
      const explanation = activeResult.facilityCompatible === false
        ? ' as competências selecionadas usam formatos diferentes e não foram somadas. Selecione competências compatíveis para comparar as unidades.'
        : ' cada célula mostra doses aplicadas na unidade e na vacina indicada. A faixa etária, o sexo e a raça/cor são filtros quando constam no pacote; o bairro é o cadastrado para a unidade no CNES.';
      methodNote.replaceChildren(strong, document.createTextNode(explanation));
    } else {
      if (pniFilters) pniFilters.hidden = true;
      if (pniMatrix) pniMatrix.hidden = true;
      resultPanel.classList.remove('is-pni-facility-report');
    }
    if (!pniEstablishments && activeReport.id === 'pqavs-cobertura-vacinal') {
      const methodNote = $('reportMethodNote');
      const strong = document.createElement('strong'); strong.textContent = activeReport.methodTitle;
      methodNote.replaceChildren(strong, document.createTextNode(activeReport.methodText));
    } else if (activeReport.id === 'sinan-saude-trabalhador' && activeView === 'detail') {
      const methodNote = $('reportMethodNote');
      const strong = document.createElement('strong'); strong.textContent = 'Como ler esta tabela:';
      methodNote.replaceChildren(strong, document.createTextNode(' os campos da ficha aparecem em colunas. Cada linha reúne uma combinação que ocorreu nas notificações; “Notificações” mostra quantos registros tiveram essa combinação e “% do recorte” compara com o total selecionado.'));
    } else if (activeReport.system === 'sinasc') {
      const methodNote = $('reportMethodNote');
      const strong = document.createElement('strong'); strong.textContent = 'Como interpretar este relatório:';
      methodNote.replaceChildren(strong, document.createTextNode(activeView === 'detail'
        ? ' cada linha mostra um nascido vivo do estabelecimento. O registro não identifica mãe ou bebê; campos ausentes aparecem como não informados.'
        : activeReport.methodText));
    }
    const pniData = pniEstablishments ? pniFacilityMatrixData(rows) : null;
    const displayRowCount = pniEstablishments ? pniData.facilities.length : rows.length;
    const pageCount = Math.max(1, Math.ceil(displayRowCount / tablePageSize));
    tablePage = Math.min(Math.max(1, tablePage), pageCount);
    const pageRows = pniEstablishments ? [] : rows.slice((tablePage - 1) * tablePageSize, tablePage * tablePageSize);
    const metrics = activeResult.metrics || [];
    const columns = tableColumns();
    if (!pniEstablishments) renderHeader(columns);
    const body = $('reportRows'); body.replaceChildren();
    const foot = $('reportTotals');
    const sinanWorkhealthDetail = activeReport.id === 'sinan-saude-trabalhador' && activeView === 'detail';
    foot.hidden = false;
    if (!pniEstablishments) for (const row of pageRows) {
      const tr = document.createElement('tr');
      columns.forEach((column, index) => tr.append(renderTableCell(row, column, index === 0)));
      body.append(tr);
    }
    if (!pniEstablishments && !rows.length) {
      const tr = document.createElement('tr');
      const emptyText = activeReport.remoteSource && activeResult.emptyStateMessage
        ? activeResult.emptyStateMessage
        : 'Nenhum resultado corresponde aos filtros aplicados.';
      tr.append(buildCell('td', emptyText, 'primary-cell'));
      const spacer = document.createElement('td'); spacer.colSpan = Math.max(1, columns.length - 1); tr.append(spacer); body.append(tr);
    }

    const totals = totalsFor(rows, metrics);
    const occupancyTotals = activeReport.tableMode === 'occupancy' ? occupancyTotalsFor(rows) : null;
    foot.replaceChildren();
    const countLabel = sinanWorkhealthDetail ? (rows.length < allRows.length ? 'Total visível' : 'Total do recorte') : rows.length < allRows.length ? `Total · ${formatNumber(rows.length)} itens visíveis` : 'Total';
    if (!pniEstablishments) foot.append(buildCell('td', countLabel, 'primary-cell'));
    for (const column of (pniEstablishments ? [] : columns.slice(1))) {
      if (sinanWorkhealthDetail && column.id === 'notifications') {
        foot.append(buildCell('td', formatNumber(rows.reduce((total, row) => total + (Number(row.notifications) || 0), 0))));
      } else if (sinanWorkhealthDetail && column.id === 'share') {
        const visibleNotifications = rows.reduce((total, row) => total + (Number(row.notifications) || 0), 0);
        const totalNotifications = Number(activeResult.records) || 0;
        const visibleShare = totalNotifications ? visibleNotifications * 100 / totalNotifications : 0;
        foot.append(buildCell('td', `${formatNumber(visibleShare, 1)}%`));
      } else if (sinanWorkhealthDetail) {
        foot.append(buildCell('td', ''));
      } else if (column.metricId) {
        const metricIndex = metrics.findIndex((metric) => metric.id === column.metricId);
        const value = metricIndex >= 0 ? formatScaled(totals[metricIndex], metrics[metricIndex].decimals) : '';
        foot.append(buildCell('td', column.type === 'currency' && value ? `R$ ${value}` : value));
      } else if (occupancyTotals && column.totalField) {
        const raw = Object.prototype.hasOwnProperty.call(occupancyTotals, column.totalField) ? occupancyTotals[column.totalField] : (activeView !== 'summary' ? rows.reduce((total, row) => total + (Number(String(row[column.totalField] ?? '').replace(',', '.')) || 0), 0) : null);
        const formatted = raw == null ? '' : formatNumber(raw, column.decimals);
        const totalText = column.type === 'currency' && formatted ? `R$ ${formatted}` : column.type === 'percent' && formatted ? `${formatted}%` : formatted;
        foot.append(buildCell('td', totalText, column.kind === 'action' ? 'report-action-cell' : ''));
      } else foot.append(buildCell('td', '', column.kind === 'action' ? 'report-action-cell' : ''));
    }

    $('reportCount').textContent = formatNumber(displayRowCount);
    const itemLabel = activeReport.itemLabel ? (activeView === 'detail' ? activeReport.detailItemLabel || activeReport.itemLabel : activeReport.itemLabel) : activeReport.id === 'sim-mortalidade-infantil' ? 'registros de óbitos infantis' : activeReport.system === 'sinasc' ? (activeView === 'detail' ? 'nascidos vivos' : 'estabelecimentos e meses') : activeReport.id === 'sih-rd-fluxo' ? (activeView === 'detail' ? 'AIHs da rota' : 'rotas de origem e destino') : activeReport.system === 'srag' ? (activeView === 'full' ? 'combinações de semana e faixa etária' : activeView === 'detail' ? 'faixas etárias' : 'semanas epidemiológicas') : activeReport.system === 'sim' ? (activeView === 'full' ? 'combinações de semana e causa básica' : activeView === 'detail' ? 'categorias de causa básica' : 'semanas') : activeReport.system === 'sinan' ? (activeView === 'full' ? 'combinações de semana, unidade e residência' : activeView === 'detail' ? 'unidades e municípios de residência' : 'semanas epidemiológicas') : activeReport.tableMode === 'flat' ? 'lançamentos' : activeReport.tableMode === 'occupancy' ? (activeView === 'summary' ? 'estabelecimentos' : activeView === 'detail' ? 'AIHs' : 'serviços profissionais') : activeView === 'summary' ? 'estabelecimentos' : (activeReport.system === 'sih' ? 'combinações de procedimento' : 'procedimentos');
    $('reportTableHint').textContent = pniEstablishments
      ? `${formatNumber(displayRowCount)} unidades · matriz por vacina · página ${formatNumber(tablePage)} de ${formatNumber(pageCount)}`
      : `${formatNumber(rows.length)} de ${formatNumber(allRows.length)} ${itemLabel} · página ${formatNumber(tablePage)} de ${formatNumber(pageCount)} · filtre ou ordene pelos cabeçalhos`;
    renderTablePagination(displayRowCount, pageCount);
    const locationParts = [activeResult.municipality || 'Todos os municípios', activeResult.state || stateNames[activeResult.uf] || activeResult.uf];
    const appliedFilters = Array.isArray(activeResult.filters) ? activeResult.filters : [
      ...(activeResult.managerCode ? [{ label:'Gestor da produção', value:activeResult.manager }] : []),
      ...(activeResult.legalNatureCode ? [{ label:'Natureza jurídica', value:activeResult.legalNature }] : [])
    ];
    for (const filter of appliedFilters) if (filter?.label && filter?.value) locationParts.push(`${filter.label}: ${filter.value}`);
    const fileSummary = activeMonths.length > 1 ? `${formatNumber(activeMonths.length)} competências consultadas` : activeResult.file || '';
    if (activeReport.id === 'sih-rd-fluxo' && activeView === 'detail' && activeResult.detailSubtitle) locationParts.push(activeResult.detailSubtitle);
    $('reportSubtitle').textContent = `${formatCompetencies(activeMonths, activeYear)} · ${locationParts.join(' · ')} · ${fileSummary}`;
    $('reportTitle').textContent = activeView === 'full' ? activeReport.summaryTitle : activeReport.monthlyDetail ? (activeView === 'detail' ? `${activeReport.detailTitlePrefix} · ${activeResult.establishmentName || ''}` : activeReport.summaryTitle) : activeReport.system === 'sinasc' && activeView === 'detail' ? `Nascimentos · ${activeResult.establishmentName || `CNES ${activeCnes}`}` : activeReport.system === 'srag' ? (activeView === 'detail' ? `Faixas etárias · ${activeResult.establishmentName || 'semana epidemiológica'}` : activeReport.summaryTitle) : activeReport.id === 'sinan-saude-trabalhador' && activeView === 'detail' ? `${activeResult.establishmentName || 'Detalhamento do agravo'} · notificações cruzadas` : activeReport.system === 'sinan' ? (activeView === 'detail' ? `Unidades e residência · ${activeResult.establishmentName || 'semana epidemiológica'}` : activeReport.summaryTitle) : activeReport.system === 'sim' ? (activeView === 'detail' ? `Causas básicas · ${activeResult.establishmentName || 'CID-10'}` : activeReport.summaryTitle) : activeReport.id === 'sih-rd-fluxo' && activeView === 'detail' ? (activeResult.detailTitle || 'AIHs da rota') : activeReport.tableMode === 'flat' || activeView === 'summary' ? activeReport.summaryTitle : activeView === 'services' ? `Serviços profissionais · AIH ${activeAih}` : `${activeReport.detailTitlePrefix} · ${activeResult.establishmentName || `CNES ${activeCnes}`}`;
    $('reportSearch').placeholder = activeReport.id === 'sim-mortalidade-infantil' ? activeReport.tableSearchDetail : activeReport.system === 'sinasc' ? (activeView === 'detail' ? 'Buscar residência, parto ou outro dado' : 'Buscar estabelecimento ou CNES') : activeView === 'summary' ? activeReport.tableSearchSummary : activeView === 'full' && activeReport.system === 'sinan' ? 'Buscar semana, unidade, CNES ou residência' : activeView === 'full' && activeReport.system === 'sim' ? 'Buscar semana, causa básica ou capítulo CID-10' : activeView === 'full' && activeReport.system === 'srag' ? 'Buscar semana ou faixa etária' : activeView === 'services' ? 'Buscar profissional, procedimento ou CNS' : activeReport.tableSearchDetail;
    if (pniEstablishments) {
      $('reportTitle').textContent = activeReport.summaryTitle;
      $('reportSubtitle').textContent = `${formatCompetencies(activeMonths, activeYear)} · Município de aplicação: ${activeResult.municipality || 'selecionado'} · Produção do PNI agrupada por CNES`;
      $('reportSearch').placeholder = 'Buscar estabelecimento ou CNES';
    }
    renderKpis(rows, totals, metrics);
    if (pniEstablishments) renderPniFacilityMatrix(rows, pniData);
    const notes = $('reportNotes'); notes.replaceChildren();
    for (const note of activeResult.notes || []) {
      const line = document.createElement('p'); line.textContent = note; notes.append(line);
    }
    $('backToSummary').hidden = activeView === 'full' || (activeReport.tableMode === 'flat' && activeReport.id !== 'sih-rd-fluxo' && !((['sinan','sim','srag','sinasc'].includes(activeReport.system) || activeReport.monthlyDetail) && activeView === 'detail')) || activeView === 'summary';
    $('backToSummary').textContent = activeReport.backLabel && activeView !== 'services' ? activeReport.backLabel : activeView === 'services' ? '← AIH' : activeReport.id === 'sih-rd-fluxo' ? '← Fluxo' : activeReport.system === 'sinasc' ? '← Estabelecimentos' : activeReport.system === 'sim' ? '← Resultados' : ['srag','sinan'].includes(activeReport.system) ? '← Semanas epidemiológicas' : '← Estabelecimentos';
    resultPanel.hidden = false;
    empty.hidden = true;
    updateTableDefaultControls();
  }

  function occupancyTotalsFor(rows) {
    const sum = (field) => rows.reduce((total, row) => total + (Number(String(row[field] ?? '').replace(',', '.')) || 0), 0);
    if ((activeResult?.months || []).length > 1) {
      const capacityByProvider = new Map();
      for (const row of rows) {
        const code = String(row.code || row.cnes || row.label || '');
        const previous = capacityByProvider.get(code);
        if (!previous || Number(row._competenceMonth) > Number(previous._competenceMonth)) capacityByProvider.set(code, row);
      }
      const capacityRows = [...capacityByProvider.values()];
      const bedsKnown = capacityRows.every((row) => row.bedsSus != null && row.bedsSus !== '');
      const beds = bedsKnown ? capacityRows.reduce((total, row) => total + (Number(row.bedsSus) || 0), 0) : null;
      const actualDays = sum('dailyCount');
      const visibleMonths = [...new Set(rows.map((row) => Number(row._competenceMonth)).filter((month) => month >= 1 && month <= 12))];
      const calendarDays = visibleMonths.reduce((total, month) => total + new Date(activeYear, month, 0).getDate(), 0);
      const bedDays = (beds || 0) * calendarDays;
      const rejected = sum('rejectedCount');
      const processed = sum('aihCount');
      const rowsByProviderMonth = new Map(rows.map((row) => [`${row._competenceMonth}:${row.code || row.cnes || row.label}`, row]));
      const monthlyBalances = visibleMonths.map((month) => capacityRows.reduce((balance, provider) => {
        const code = provider.code || provider.cnes || provider.label;
        const row = rowsByProviderMonth.get(`${month}:${code}`);
        const days = new Date(activeYear, month, 0).getDate();
        const daily = (Number(row?.dailyCount) || 0) + (Number(row?.rejectedDays) || 0);
        return balance + (Number(provider.bedsSus) || 0) - (days ? daily / days : 0);
      }, 0));
      return {
        bedsSus:beds,
        aihCount:processed,
        dailyCount:actualDays,
        averageDaily:calendarDays ? actualDays / calendarDays : null,
        occupancyRate:bedDays ? actualDays / bedDays * 100 : null,
        potentialBalance:monthlyBalances.length ? monthlyBalances.reduce((total, value) => total + value, 0) / monthlyBalances.length : null,
        rejectionRate:processed + rejected ? rejected / (processed + rejected) * 100 : 0,
        rejectedCount:rejected
      };
    }
    const daysInMonth = Number(activeResult?.daysInMonth) || 0;
    const knownBedRows = rows.filter((row) => row.bedsSus != null && row.bedsSus !== '');
    const allBedsKnown = knownBedRows.length === rows.length;
    const beds = allBedsKnown ? sum('bedsSus') : null;
    const actualDays = sum('dailyCount');
    const knownActualDays = knownBedRows.reduce((total, row) => total + (Number(row.dailyCount) || 0), 0);
    const rejectedDays = knownBedRows.reduce((total, row) => total + (Number(row.rejectedDays) || 0), 0);
    const processed = sum('aihCount');
    const rejected = sum('rejectedCount');
    const average = daysInMonth ? actualDays / daysInMonth : 0;
    const potentialAverage = daysInMonth ? (knownActualDays + rejectedDays) / daysInMonth : 0;
    return {
      bedsSus:beds, aihCount:processed, dailyCount:actualDays,
      averageDaily:average, occupancyRate:beds ? knownActualDays / daysInMonth / beds * 100 : null,
      potentialBalance:beds == null ? null : beds - potentialAverage,
      rejectionRate:processed + rejected ? rejected / (processed + rejected) * 100 : 0,
      rejectedCount:rejected
    };
  }

  function renderTablePagination(totalRows, pageCount) {
    const info = $('reportPageInfo');
    if (info) info.textContent = totalRows ? `Página ${formatNumber(tablePage)} de ${formatNumber(pageCount)}` : 'Nenhuma linha';
    const previous = $('reportPagePrevious');
    const next = $('reportPageNext');
    if (previous) previous.disabled = tablePage <= 1;
    if (next) next.disabled = tablePage >= pageCount;
    const size = $('reportPageSize');
    if (size && size.value !== String(tablePageSize)) size.value = String(tablePageSize);
  }

  function closeColumnFilterMenu() {
    if (columnFilterMenu?.node?.isConnected) columnFilterMenu.node.remove();
    columnFilterMenu = null;
  }

  function resetTableViewState() {
    closeColumnFilterMenu();
    columnFilters = new Map();
    sortState = null;
    tablePage = 1;
    tablePageSize = activeView === 'full' ? 250 : 100;
    pniFacilityFilterSelections = new Map();
    pniFacilityFilterKey = '';
  }

  function tableSettings() {
    const columns = tableColumns();
    const filters = {};
    for (const [columnId, excluded] of columnFilters) {
      const column = columns.find((item) => item.id === columnId && item.filterable);
      if (!column || !excluded.size) continue;
      const available = [...new Set(allRows.map((row) => columnFilterToken(row, column)))];
      const included = available.filter((token) => !excluded.has(token));
      const removed = available.filter((token) => excluded.has(token));
      filters[columnId] = included.length <= removed.length
        ? { mode:'include', values:included }
        : { mode:'exclude', values:removed };
    }
    const settings = { search:$('reportSearch').value.trim().slice(0, 120), sort:sortState, columns:filters };
    if (activeReport.id === 'pqavs-aplicacoes-estabelecimento') {
      settings.pniFilters = Object.fromEntries([...pniFacilityFilterSelections].map(([field, values]) => [field, [...values].slice(0, 2000)]));
    }
    return settings;
  }

  function restoreTableDefaults() {
    const saved = reportDefaults.get(activeReport.id)?.table?.[tablePreferenceView()];
    if (!saved || typeof saved !== 'object') return;
    $('reportSearch').value = typeof saved.search === 'string' ? saved.search.slice(0, 120) : '';
    if (activeReport.id === 'pqavs-aplicacoes-estabelecimento' && saved.pniFilters && typeof saved.pniFilters === 'object') {
      for (const definition of pniFacilityFilterDefinitions) {
        const values = saved.pniFilters[definition.id];
        if (!Array.isArray(values)) continue;
        const available = new Set(pniFacilityOptions(definition.id).map((option) => option.value));
        const selected = new Set(values.filter((value) => typeof value === 'string' && available.has(value)));
        if (values.length === 0) pniFacilityFilterSelections.set(definition.id, selected);
        else if (selected.size > 0 && selected.size < available.size) pniFacilityFilterSelections.set(definition.id, selected);
      }
    }
    const columns = tableColumns();
    const sortable = columns.find((column) => column.id === saved.sort?.columnId && column.sortable);
    sortState = sortable && ['asc', 'desc'].includes(saved.sort.direction) ? { columnId:sortable.id, direction:saved.sort.direction } : null;
    for (const [columnId, setting] of Object.entries(saved.columns || {})) {
      const column = columns.find((item) => item.id === columnId && item.filterable);
      if (!column || !setting || !Array.isArray(setting.values)) continue;
      const values = new Set(setting.values.filter((item) => typeof item === 'string'));
      const excluded = setting.mode === 'include'
        ? new Set(allRows.map((row) => columnFilterToken(row, column)).filter((token) => !values.has(token)))
        : new Set(values);
      if (excluded.size) columnFilters.set(columnId, excluded);
    }
  }

  function updateTableDefaultControls() {
    const saved = reportDefaults.get(activeReport.id)?.table?.[tablePreferenceView()];
    $('tableDefaultActions').hidden = false;
    $('clearTableDefault').hidden = !saved;
    $('saveTableDefault').textContent = saved ? 'Atualizar padrão' : 'Salvar filtros como padrão';
  }

  async function saveTableDefault() {
    const button = $('saveTableDefault');
    button.disabled = true;
    try {
      const data = await api({ action:'report_defaults_save', report:activeReport.id, scope:'table', view:tablePreferenceView(), settings:tableSettings() });
      reportDefaults.set(activeReport.id, data.defaults || {});
      updateTableDefaultControls();
      button.textContent = 'Padrão salvo';
    } catch (error) { showNotice(error.message || 'Não foi possível salvar os filtros.', 'error'); }
    finally { button.disabled = false; }
  }

  async function clearTableDefault() {
    const button = $('clearTableDefault');
    button.disabled = true;
    try {
      const data = await api({ action:'report_defaults_delete', report:activeReport.id, scope:'table', view:tablePreferenceView() });
      reportDefaults.set(activeReport.id, data.defaults || {});
      updateTableDefaultControls();
    } catch (error) { showNotice(error.message || 'Não foi possível remover os filtros salvos.', 'error'); }
    finally { button.disabled = false; }
  }

  function positionColumnFilterMenu() {
    if (!columnFilterMenu?.node?.isConnected) return;
    const menu = columnFilterMenu.node;
    const anchor = columnFilterMenu.anchor;
    const rect = anchor.getBoundingClientRect();
    const width = Math.min(350, window.innerWidth - 20);
    menu.style.width = `${width}px`;
    menu.style.left = `${Math.max(10, Math.min(window.innerWidth - width - 10, rect.right - width))}px`;
    const menuHeight = menu.getBoundingClientRect().height;
    const below = rect.bottom + 8;
    menu.style.top = `${below + menuHeight <= window.innerHeight - 10 ? below : Math.max(10, rect.top - menuHeight - 8)}px`;
  }

  function drawColumnFilterOptions() {
    if (!columnFilterMenu) return;
    const { column, node, pending, search, values } = columnFilterMenu;
    const list = node.querySelector('.report-column-filter-options');
    const count = node.querySelector('.report-column-filter-count');
    list.replaceChildren();
    const query = search.value.trim().toLocaleLowerCase('pt-BR');
    const matching = [...values.entries()].filter(([, label]) => !query || label.toLocaleLowerCase('pt-BR').includes(query));
    matching.sort((a, b) => a[1].localeCompare(b[1], 'pt-BR', { numeric:true, sensitivity:'base' }));
    const limit = 300;
    for (const [token, label] of matching.slice(0, limit)) {
      const option = document.createElement('label'); option.className = 'report-column-filter-option';
      const checkbox = document.createElement('input'); checkbox.type = 'checkbox'; checkbox.checked = !pending.has(token);
      checkbox.addEventListener('change', () => {
        if (checkbox.checked) pending.delete(token); else pending.add(token);
        count.textContent = `${formatNumber(Math.max(0, values.size - pending.size))} selecionados de ${formatNumber(values.size)}`;
      });
      option.append(checkbox, buildCell('span', label || '(Vazio)')); list.append(option);
    }
    if (!matching.length) list.append(buildCell('p', 'Nenhum valor encontrado.', 'report-column-filter-empty'));
    const remainder = matching.length - limit;
    const selectedCount = Math.max(0, values.size - [...pending].filter((token) => values.has(token)).length);
    const matchingSelectedCount = matching.filter(([token]) => !pending.has(token)).length;
    count.textContent = `${formatNumber(selectedCount)} de ${formatNumber(values.size)} selecionados${remainder > 0 ? ` · ${formatNumber(remainder)} correspondências não exibidas` : ''}`;
    const selectAll = node.querySelector('[data-filter-bulk="select"]');
    const deselectAll = node.querySelector('[data-filter-bulk="deselect"]');
    const clear = node.querySelector('[data-filter-clear]');
    selectAll.disabled = matchingSelectedCount === matching.length;
    deselectAll.disabled = matchingSelectedCount === 0 || matching.length === 0;
    clear.disabled = !columnFilters.has(column.id);
    positionColumnFilterMenu();
  }

  function openColumnFilterMenu(column, anchor) {
    closeColumnFilterMenu();
    const values = new Map();
    for (const row of rowsMatchingFilters(column.id)) {
      const token = columnFilterToken(row, column);
      if (!values.has(token)) values.set(token, columnDisplayValue(row, column));
    }
    const node = document.createElement('div'); node.className = 'report-column-filter-menu';
    node.setAttribute('role', 'dialog'); node.setAttribute('aria-label', `Filtro da coluna ${column.label}`);
    const title = buildCell('strong', column.label, 'report-column-filter-title');
    const search = document.createElement('input'); search.type = 'search'; search.className = 'report-column-filter-search'; search.placeholder = 'Pesquisar valores…'; search.setAttribute('aria-label', `Pesquisar valores em ${column.label}`);
    const count = buildCell('span', '', 'report-column-filter-count');
    count.setAttribute('aria-live', 'polite');
    const list = document.createElement('div'); list.className = 'report-column-filter-options';
    const controls = document.createElement('div'); controls.className = 'report-column-filter-controls';
    const selectAll = buildCell('button', 'Selecionar todos', 'report-column-filter-link'); selectAll.type = 'button'; selectAll.dataset.filterBulk = 'select';
    selectAll.title = 'Marca todos os valores encontrados na pesquisa; com a busca vazia, marca todos.';
    selectAll.addEventListener('click', () => {
      const query = search.value.trim().toLocaleLowerCase('pt-BR');
      if (!query) columnFilterMenu.pending.clear();
      else for (const [token, label] of values) if (label.toLocaleLowerCase('pt-BR').includes(query)) columnFilterMenu.pending.delete(token);
      drawColumnFilterOptions();
    });
    const deselectAll = buildCell('button', 'Desmarcar todos', 'report-column-filter-link'); deselectAll.type = 'button'; deselectAll.dataset.filterBulk = 'deselect';
    deselectAll.title = 'Desmarca todos os valores encontrados na pesquisa; com a busca vazia, desmarca todos.';
    deselectAll.addEventListener('click', () => {
      const query = search.value.trim().toLocaleLowerCase('pt-BR');
      for (const [token, label] of values) if (!query || label.toLocaleLowerCase('pt-BR').includes(query)) columnFilterMenu.pending.add(token);
      drawColumnFilterOptions();
    });
    const clear = buildCell('button', 'Limpar filtro', 'report-column-filter-link'); clear.type = 'button'; clear.dataset.filterClear = 'true';
    clear.addEventListener('click', () => { columnFilters.delete(column.id); tablePage = 1; closeColumnFilterMenu(); renderTable(); });
    controls.append(selectAll, deselectAll, clear);
    const scopeHint = buildCell('span', 'Com pesquisa, as ações valem para os resultados encontrados.', 'report-column-filter-bulk-note');
    const sort = document.createElement('div'); sort.className = 'report-column-filter-sort';
    const ascending = buildCell('button', column.type === 'number' || column.type === 'currency' ? 'Menor para maior' : 'A → Z', 'report-column-filter-sort-button'); ascending.type = 'button';
    const descending = buildCell('button', column.type === 'number' || column.type === 'currency' ? 'Maior para menor' : 'Z → A', 'report-column-filter-sort-button'); descending.type = 'button';
    ascending.addEventListener('click', () => { sortState = { columnId:column.id, direction:'asc' }; tablePage = 1; closeColumnFilterMenu(); renderTable(); });
    descending.addEventListener('click', () => { sortState = { columnId:column.id, direction:'desc' }; tablePage = 1; closeColumnFilterMenu(); renderTable(); });
    sort.append(ascending, descending);
    const footer = document.createElement('div'); footer.className = 'report-column-filter-footer';
    const cancel = buildCell('button', 'Cancelar', 'report-column-filter-cancel'); cancel.type = 'button'; cancel.addEventListener('click', closeColumnFilterMenu);
    const apply = buildCell('button', 'Aplicar filtro', 'report-column-filter-apply'); apply.type = 'button';
    apply.addEventListener('click', () => {
      if (columnFilterMenu.pending.size) columnFilters.set(column.id, new Set(columnFilterMenu.pending)); else columnFilters.delete(column.id);
      tablePage = 1; closeColumnFilterMenu(); renderTable();
    });
    footer.append(cancel, apply);
    node.append(title, search, controls, scopeHint, count, list, sort, footer);
    node.addEventListener('click', (event) => event.stopPropagation());
    search.addEventListener('input', drawColumnFilterOptions);
    columnFilterMenu = { node, column, anchor, pending:new Set(columnFilters.get(column.id) || []), search, values };
    document.body.append(node);
    drawColumnFilterOptions();
    search.focus({ preventScroll:true });
  }

  function rememberResult(view, cnes, data, aih = activeAih, months = activeMonths) {
    const key = resultKey(view, cnes, view === 'services' ? aih : '', months);
    results.set(key, data);
    return data;
  }

  function resultKey(view, cnes, aih = '', months = activeMonths) {
    const filters = selectedFilters();
    const route = activeReport.id === 'sih-rd-fluxo' && view === 'detail' ? [activeOriginCode, activeDestinationCode] : activeReport.id === 'sim-mortalidade' && view === 'detail' ? [activeSimCauseCode] : [];
    return JSON.stringify([activeReport.id, activeYear, [...months], filters.uf, filters.municipalityCode, ...Object.values(filterDefinitions).map((definition) => filters[definition.field]), view, cnes || '', aih || '', ...route]);
  }

  function cachedResult(view, cnes, aih = '', months = activeMonths) {
    return results.get(resultKey(view, cnes, aih, months));
  }

  function routeUrl(view, cnes = '', aih = '', months = activeMonths, route = null) {
    const next = new URL(location.href);
    const filters = selectedFilters();
    for (const key of ['group','subgroup','form','complexity','financing','modality','registration','cbo','cid','service_class','habilitation','sex']) next.searchParams.delete(`sg_${key}`);
    next.searchParams.set('relatorio', activeReport.id);
    next.searchParams.delete('pnivista');
    next.searchParams.set('ano', String(activeYear));
    next.searchParams.delete('mes');
    for (const month of months) next.searchParams.append('mes', String(month));
    next.searchParams.set('uf', filters.uf);
    const queryValues = [['municipio', filters.municipalityCode], ...Object.values(filterDefinitions).map((definition) => [definition.queryKey, filters[definition.field]])];
    for (const [key, rawValues] of queryValues) {
      next.searchParams.delete(key);
      for (const value of normalizeSelectedValues(rawValues)) next.searchParams.append(key, value);
    }
    if (activeReport.id === 'sinan-saude-trabalhador') {
      next.searchParams.delete('cnes');
      if (view === 'detail' && sinanWorkhealthAgravoCodes.has(String(cnes || '').toUpperCase())) next.searchParams.set('agravo', String(cnes).toUpperCase());
      else next.searchParams.delete('agravo');
    } else {
      next.searchParams.delete('agravo');
      if (view !== 'summary' && cnes) next.searchParams.set('cnes', cnes); else next.searchParams.delete('cnes');
    }
    if (view === 'services' && aih) next.searchParams.set('aih', aih); else next.searchParams.delete('aih');
    if (activeReport.id === 'sih-rd-fluxo' && view === 'detail' && activeOriginCode && activeDestinationCode) {
      next.searchParams.set('origem', activeOriginCode);
      next.searchParams.set('destino', activeDestinationCode);
    } else {
      next.searchParams.delete('origem');
      next.searchParams.delete('destino');
    }
    if (activeReport.id === 'sim-mortalidade' && view === 'detail' && route?.causeCode) next.searchParams.set('causa', route.causeCode);
    else next.searchParams.delete('causa');
    history.pushState({ view, cnes, agravoCode:activeReport.id === 'sinan-saude-trabalhador' && view === 'detail' ? String(cnes || '').toUpperCase() : '', aih, originCode:activeOriginCode, destinationCode:activeDestinationCode, causeCode:route?.causeCode || '' }, '', next);
  }

  function reportKindsForView(view) {
    const requiredKinds = activeReport.kindsByView?.[view] || activeReport.requiredKinds || [activeReport.kind];
    // alwaysOptionalKinds: extra files used in every view when the state publishes them (e.g. radiotherapy AR).
    const optionalKinds = [...(view === 'detail' ? (activeReport.optionalKinds || []) : []), ...(activeReport.alwaysOptionalKinds || [])];
    return { requiredKinds, optionalKinds, kinds:[...new Set([...requiredKinds, ...optionalKinds])] };
  }

  async function findOrDownloadFile(year, month, uf) {
    const local = localFor(year, month, uf);
    if (local) return local;
    setLoader(true, 'Consultando o arquivo oficial', `Localizando ${activeReport.sourceLabel} de ${stateNames[uf]} · ${monthNames[month - 1]} de ${year} no DATASUS.`, null, true);
    const listing = await api({ action: 'files', system: activeReport.system, year: Number(year), month: Number(month), uf });
    const prefix = `${activeReport.kind}${uf}${String(year).slice(-2)}${String(month).padStart(2, '0')}`;
    const file = (listing.files || []).find((item) => item.kind === activeReport.kind && String(item.uf || '').toUpperCase() === uf && item.name?.toUpperCase().startsWith(prefix));
    if (!file) throw new Error(`O DATASUS ainda não disponibilizou o arquivo ${activeReport.kind} desta competência para ${stateNames[uf]}.`);
    if (file.downloaded && file.local_path) {
      const item = { ...file, path: file.local_path, system: activeReport.systemCode, year: Number(year), month: Number(month), uf };
      addLocalFiles([item]); return item;
    }
    setLoader(true, 'Baixando o DBC oficial', `${file.name} · o tempo depende da conexão com o DATASUS.`, null, true);
    const downloaded = await api({ action: 'download', system: activeReport.system, year: Number(year), month: Number(month), uf, names: [file.name] });
    const saved = (downloaded.files || []).find((item) => item.name?.toUpperCase() === file.name.toUpperCase());
    if (!saved?.path) throw new Error('O DATASUS não confirmou a gravação do arquivo baixado.');
    const item = { ...file, ...saved, system: activeReport.systemCode, kind: activeReport.kind, uf, year: Number(year), month: Number(month), path: saved.path };
    addLocalFiles([item]);
    return item;
  }

  async function findOrDownloadReportFiles(year, month, uf, view = 'summary') {
    const { requiredKinds, optionalKinds, kinds } = reportKindsForView(view);
    const filesByKind = {};
    for (const kind of kinds) {
      const local = localForKind(year, month, uf, kind);
      if (local) {
        filesByKind[kind] = local;
        updateDownloadTask(year, month, kind, 'ready');
      } else updateDownloadTask(year, month, kind, 'checking');
    }
    if (kinds.every((kind) => filesByKind[kind])) return filesByKind;
    setLoader(true, 'Consultando os arquivos oficiais', `${stateNames[uf]} · ${monthNames[month - 1]} de ${year} · localizando ${kinds.map((kind) => `${activeReport.systemCode}/${kind}`).join(' e ')} no DATASUS.`, null, true);
    let listing;
    try {
      listing = await api({ action:'files', system:activeReport.system, year:Number(year), month:Number(month), uf });
    } catch (error) {
      if (requiredKinds.every((kind) => filesByKind[kind])) {
        for (const kind of optionalKinds) if (!filesByKind[kind]) updateDownloadTask(year, month, kind, 'unavailable');
        return filesByKind;
      }
      for (const kind of requiredKinds) if (!filesByKind[kind]) updateDownloadTask(year, month, kind, 'error');
      throw error;
    }
    const pendingDownloads = [];
    for (const kind of kinds) {
      if (filesByKind[kind]) continue;
      const prefix = `${kind}${uf}${String(year).slice(-2)}${String(month).padStart(2, '0')}`;
      const file = (listing.files || []).find((item) => item.kind === kind && String(item.uf || '').toUpperCase() === uf && item.name?.toUpperCase().startsWith(prefix));
      if (!file) {
        if (requiredKinds.includes(kind)) {
          updateDownloadTask(year, month, kind, 'error');
          throw new Error(`O DATASUS ainda não disponibilizou o arquivo ${activeReport.systemCode}/${kind} desta competência para ${stateNames[uf]}.`);
        }
        updateDownloadTask(year, month, kind, 'unavailable');
        continue;
      }
      if (file.downloaded && file.local_path) {
        const item = { ...file, path:file.local_path, system:activeReport.systemCode, year:Number(year), month:Number(month), uf, kind };
        filesByKind[kind] = item;
        addLocalFiles([item]);
        updateDownloadTask(year, month, kind, 'ready');
      } else pendingDownloads.push({ kind, file });
    }
    const orderedDownloads = [
      ...pendingDownloads.filter(({ kind }) => requiredKinds.includes(kind)),
      ...pendingDownloads.filter(({ kind }) => optionalKinds.includes(kind))
    ];
    for (const { kind, file } of orderedDownloads) {
      const optional = optionalKinds.includes(kind);
      const taskIndex = [...downloadTasks.keys()].indexOf(downloadTaskKey(year, month, kind)) + 1;
      updateDownloadTask(year, month, kind, 'downloading', file.name);
      setLoader(true, taskIndex ? `Baixando arquivo ${taskIndex} de ${downloadTasks.size}` : 'Baixando arquivo DATASUS', `${file.name} · ${monthNames[month - 1]} de ${year}. Aguarde a conclusão antes do próximo arquivo.`, null, true);
      try {
        const downloaded = await downloadReportFile({ system:activeReport.system, year:Number(year), month:Number(month), uf, names:[file.name] });
        const saved = (downloaded.files || []).find((item) => item.name?.toUpperCase() === file.name.toUpperCase());
        if (!saved?.path) throw new Error(`O DATASUS não confirmou a gravação do arquivo ${file.name}.`);
        const item = { ...file, ...saved, system:activeReport.systemCode, kind, uf, year:Number(year), month:Number(month), path:saved.path };
        filesByKind[kind] = item;
        addLocalFiles([item]);
        updateDownloadTask(year, month, kind, 'ready', file.name);
      } catch (error) {
        updateDownloadTask(year, month, kind, 'error');
        if (optional) continue;
        throw error;
      }
    }
    for (const kind of requiredKinds) {
      if (!filesByKind[kind]) throw new Error(`Não foi possível localizar o arquivo SIH/${kind} desta competência.`);
    }
    return filesByKind;
  }

  async function ensureConverted(file) {
    setLoader(true, 'Preparando a base para leitura', `${file.name} · verificando a cópia convertida neste computador.`, null, true);
    let conversion = await api({ action: 'convert_start', path: file.path });
    if (conversion.done && conversion.dbf_path) return conversion.dbf_path;
    if (!conversion.job_id) throw new Error('O TabulaSUS não retornou uma tarefa de preparação válida.');
    const conversionJobId = conversion.job_id;
    while (true) {
      setLoader(true, conversion.stage || 'Preparando a base para leitura', conversion.message || `${file.name} · leitura em andamento.`, conversion.progress ?? 1);
      await new Promise((resolve) => setTimeout(resolve, 900));
      conversion = await reportJobStatus('convert_status', conversionJobId);
      if (conversion.status === 'error') throw new Error(conversion.message || 'Não foi possível preparar o arquivo.');
      if (conversion.status === 'done') {
        if (!conversion.dbf_path) throw new Error('A preparação terminou sem localizar a base pronta.');
        return conversion.dbf_path;
      }
    }
  }

  function stampMonthlyResult(data, year, month) {
    const competence = `${String(month).padStart(2, '0')}/${year}`;
    return {
      ...data,
      year,
      month,
      competence,
      rows: (data.rows || []).map((row) => ({
        ...row,
        competence,
        _competenceMonth: month,
        _competenceYear: year,
        _monthDays: Number(data.daysInMonth) || Number(row._monthDays) || 0
      }))
    };
  }

  function combineMonthlyKpis(monthlyResults, rows, months, year) {
    const first = monthlyResults[0]?.kpis;
    if (!Array.isArray(first)) return undefined;
    if (months.length === 1) return first;
    if (activeReport.id === 'sinan-saude-trabalhador') {
      const hasPublishedData = rows.some((row) => row.available !== false);
      return [
        { label:'NOTIFICAÇÕES', value:hasPublishedData ? { value:monthlyResults.reduce((total, result) => total + (Number(result.records) || 0), 0) } : { text:'—' } },
        { label:'AGRAVOS COM BASE PUBLICADA', value:{ value:new Set(rows.filter((row) => row.available !== false).map((row) => String(row.agravoCode || '')).filter(Boolean)).size } }
      ];
    }
    if (activeReport.id === 'cnes-salas-imunizacao') {
      const uniqueFacilities = new Map();
      for (const row of rows) {
        const code = String(row.cnes || row.code || '');
        if (code && !uniqueFacilities.has(code)) uniqueFacilities.set(code, row);
      }
      const unique = [...uniqueFacilities.values()];
      return [
        { label:'UNIDADES COM SALA CADASTRADA', value:{ value:unique.length } },
        { label:'SALAS REGISTRADAS NAS COMPETÊNCIAS', value:{ value:rows.reduce((sum, row) => sum + (Number(row.vaccineRoomCount) || 0), 0) } },
        { label:'UNIDADES COM VÍNCULO SUS', value:{ value:unique.filter((row) => row.susLink === 'Sim').length } },
        { label:'COMPETÊNCIAS CONSULTADAS', value:{ value:months.length } }
      ];
    }
    if (activeReport.system === 'pqavs') {
      const numerator = monthlyResults.reduce((total, result) => total + (Number(result.numerator) || 0), 0);
      const denominator = monthlyResults.reduce((total, result) => total + (Number(result.denominator) || 0), 0);
      return first.map((item, index) => {
        if (item.kind === 'percent') return { ...item, value:denominator ? { value:Math.round(numerator * 1000 / denominator) / 10, decimals:1, suffix:'%' } : { text:'—' } };
        if (item.kind === 'rate') {
          // Rates such as deaths per 100 thousand births are recomputed over the whole period, never averaged.
          const rateNumerator = monthlyResults.reduce((total, result) => total + (Number(result[item.numeratorField]) || 0), 0);
          const rateDenominator = monthlyResults.reduce((total, result) => total + (Number(result[item.denominatorField]) || 0), 0);
          return { ...item, value:rateDenominator ? { value:Math.round(rateNumerator * Number(item.scale || 1) * 10 / rateDenominator) / 10, decimals:1, suffix:item.suffix || '' } : { text:'—' } };
        }
        if (item.kind === 'goalShare') {
          // Share of the listed coverages that reach the goal over the whole period (PQA-VS indicator 4: 25% per vaccine).
          const shareDenominator = monthlyResults.reduce((total, result) => total + (Number(result[item.denominatorField]) || 0), 0);
          if (!shareDenominator || !item.fields?.length) return { ...item, value:{ text:'—' } };
          const reached = item.fields.filter((field) => monthlyResults.reduce((total, result) => total + (Number(result[field]) || 0), 0) * 100 / shareDenominator >= Number(item.threshold)).length;
          return { ...item, value:{ value:Math.round(reached * 100 / item.fields.length), decimals:0, suffix:'%' } };
        }
        if (item.kind !== 'sum') return item;
        return { ...item, value:{ ...(item.value || {}), value:monthlyResults.reduce((total, result) => total + (Number(result.kpis?.[index]?.value?.value) || 0), 0) } };
      });
    }
    if (activeReport.system === 'sisagua') {
      const analyzed = rows.reduce((total, row) => total + (Number(row.rad) || 0), 0);
      const minimum = monthlyResults.reduce((total, result) => total + (Number(result.minimum) || 0), 0);
      return [
        { label:'ANÁLISES RAD', value:{ value:analyzed } },
        { label:'MÍNIMO DA DIRETRIZ NO PERÍODO', value:{ value:minimum } },
        { label:'% DO MÍNIMO NO PERÍODO', value:minimum ? { value:Math.round(analyzed * 1000 / minimum) / 10, decimals:1, suffix:'%' } : { text:'—' } },
        first[3]
      ];
    }
    if (activeReport.system === 'sinasc') {
      if (activeView === 'detail') return [
        { label:'NASCIDOS VIVOS', value:{ value:rows.length } },
        { label:'NASCIDOS POR CESÁREA', value:{ value:rows.filter((row) => row.delivery === 'Cesárea').length } },
        { label:'PREMATUROS', value:{ value:monthlyResults.reduce((total, result) => total + (Number(result.kpis?.[2]?.value?.value) || 0), 0) } },
        { label:'BAIXO PESO', value:{ value:monthlyResults.reduce((total, result) => total + (Number(result.kpis?.[3]?.value?.value) || 0), 0) } }
      ];
      const sum = (field) => rows.reduce((total, row) => total + (Number(row[field]) || 0), 0);
      const share = (value, known) => known ? Math.round(value * 1000 / known) / 10 : 0;
      return [
        { label:'NASCIDOS VIVOS', value:{ value:sum('births') } },
        { label:'UNIDADES COM REGISTROS', value:{ value:new Set(rows.map((row) => row.cnes).filter(Boolean)).size } },
        { label:'NASCIDOS POR CESÁREA · TIPO INFORMADO', value:sum('deliveryKnown') ? { value:share(sum('cesarean'), sum('deliveryKnown')), decimals:1, suffix:'%' } : { text:'—' } },
        { label:'BAIXO PESO · PESOS INFORMADOS', value:sum('weightKnown') ? { value:share(sum('lowWeight'), sum('weightKnown')), decimals:1, suffix:'%' } : { text:'—' } }
      ];
    }
    return first.map((item, index) => {
      const label = String(item.label || '');
      if (/estabelecimentos/i.test(label)) {
        const count = new Set(rows.map((row) => String(row.code || row.cnes || '')).filter(Boolean)).size;
        return { ...item, value:{ value:count } };
      }
      if (/ocupa[cç][aã]o/i.test(label)) {
        const capacityByProvider = new Map();
        for (const row of rows) {
          const code = String(row.code || row.cnes || row.label || '');
          const previous = capacityByProvider.get(code);
          if (!previous || Number(row._competenceMonth) > Number(previous._competenceMonth)) capacityByProvider.set(code, row);
        }
        const capacityRows = [...capacityByProvider.values()].filter((row) => row.bedsSus != null && row.bedsSus !== '');
        const knownCodes = new Set(capacityRows.map((row) => String(row.code || row.cnes || row.label || '')));
        const numerator = rows.filter((row) => knownCodes.has(String(row.code || row.cnes || row.label || ''))).reduce((sum, row) => sum + (Number(row.dailyCount) || 0), 0);
        const totalDays = months.reduce((sum, month) => sum + new Date(year, month, 0).getDate(), 0);
        const totalBeds = capacityRows.reduce((sum, row) => sum + (Number(row.bedsSus) || 0), 0);
        const denominator = totalBeds * totalDays;
        return denominator ? { ...item, value:{ ...(typeof item.value === 'object' ? item.value : {}), value:numerator / denominator * 100 } } : { ...item, value:{ text:'—' } };
      }
      const values = monthlyResults.map((result) => result.kpis?.[index]?.value);
      const numeric = values.map((value) => typeof value === 'number' ? value : value && typeof value === 'object' && Number.isFinite(Number(value.value)) ? Number(value.value) : null);
      if (numeric.some((value) => value === null)) return item;
      const total = numeric.reduce((sum, value) => sum + value, 0);
      const template = values.find((value) => value && typeof value === 'object') || {};
      return { ...item, value:{ ...template, value:total } };
    });
  }

  function combineMonthlyResults(monthlyResults, months, year) {
    const first = monthlyResults[0];
    const rows = monthlyResults.flatMap((result) => result.rows || []);
    const files = [...new Set(monthlyResults.flatMap((result) => result.files?.length ? result.files : result.file ? [result.file] : []))];
    const emptyMonths = monthlyResults.filter((result) => !(result.rows || []).length).map((result) => monthNames[result.month - 1]);
    const notes = [...new Set(monthlyResults.flatMap((result) => result.notes || []))];
    if (emptyMonths.length && activeReport.system === 'sinan') {
      for (const message of monthlyResults.filter((result) => !(result.rows || []).length).map((result) => result.emptyStateMessage).filter(Boolean)) {
        if (!notes.includes(message)) notes.push(message);
      }
    } else if (emptyMonths.length && !['pqavs-aplicacoes-estabelecimento','cnes-salas-imunizacao'].includes(activeReport.id)) notes.push(`Sem registros compatíveis nos meses: ${emptyMonths.join(', ')} de ${year}.`);
    const combined = {
      ...first,
      year,
      month:months[0],
      months:[...months],
      rows,
      records:monthlyResults.reduce((total, result) => total + (Number(result.records) || 0), 0),
      files,
      file:activeReport.fileLabel || (activeReport.id === 'pqavs-aplicacoes-estabelecimento' ? 'PNI · totais agregados' : activeReport.id === 'cnes-salas-imunizacao' ? 'CNES · ST' : activeReport.remoteSource ? `${activeReport.systemCode} · CSV oficial` : files.length === 1 ? files[0] : `${files.length} arquivos DATASUS`),
      emptyStateMessage:monthlyResults.filter((result) => !(result.rows || []).length).map((result) => result.emptyStateMessage).filter(Boolean).join(' '),
      notes,
      kpis:combineMonthlyKpis(monthlyResults, rows, months, year)
    };
    if (activeReport.id === 'pqavs-aplicacoes-estabelecimento') {
      const publishedMonths = monthlyResults.filter((result) => result.facilityDataPublished);
      const formats = new Set(publishedMonths.map((result) => Number(result.facilityFormat) || 1));
      const incompatible = formats.size > 1;
      combined.facilityCompatible = !incompatible;
      combined.facilityFormat = formats.size === 1 ? [...formats][0] : null;
      combined.facilityAgeAvailable = publishedMonths.length > 0 && publishedMonths.every((result) => result.facilityAgeAvailable);
      combined.facilitySexAvailable = publishedMonths.length > 0 && publishedMonths.every((result) => result.facilitySexAvailable);
      combined.facilityRaceAvailable = publishedMonths.length > 0 && publishedMonths.every((result) => result.facilityRaceAvailable);
      combined.facilityDataPublished = publishedMonths.length > 0;
      if (incompatible) {
        combined.rows = [];
        combined.records = 0;
        combined.emptyStateMessage = 'As competências selecionadas usam versões diferentes do detalhamento por unidade. Selecione meses de mesma versão para comparar as unidades.';
        combined.notes = [...new Set([...combined.notes, 'As competências publicadas usam formatos diferentes de detalhamento por estabelecimento. O relatório não soma recortes incompatíveis.'])];
      } else if (!publishedMonths.length) {
        combined.facilityAgeAvailable = false;
        combined.facilitySexAvailable = false;
        combined.facilityRaceAvailable = false;
        combined.emptyStateMessage = 'Os totais das competências selecionadas ainda não estão disponíveis no conjunto do PNI.';
      }
    }
    if (monthlyResults.some((result) => result.totalAIHs != null)) combined.totalAIHs = monthlyResults.reduce((total, result) => total + (Number(result.totalAIHs) || 0), 0);
    if (activeReport.id === 'sim-mortalidade-infantil') combined.births = monthlyResults.reduce((total, result) => total + (Number(result.births) || 0), 0);
    return combined;
  }

  async function tabulateReportMonth(view, cnes, aih, filters, year, month, monthIndex, monthCount) {
    if (activeReport.remoteSource) {
      const pniLoaderDetail = activeReport.loaderDetail;
      setLoader(true, `Lendo arquivo oficial do ${activeReport.systemCode} · ${monthIndex + 1} de ${monthCount}`, `${monthNames[month - 1]} de ${year} · ${pniLoaderDetail || (activeReport.id === 'sim-mortalidade-infantil' ? 'óbitos e nascidos vivos por residência' : activeReport.system === 'sim' ? `óbitos ocorridos em ${filters.municipalityName || 'município escolhido'}` : activeReport.system === 'sinasc' ? 'nascidos vivos por estabelecimento' : activeReport.system === 'srag' ? 'casos por município de residência' : `unidades notificadoras de ${filters.municipalityName || 'município escolhido'}`)}.`, null, true);
      let job = await api({ action:'tabulate_start', predefinedReport:activeReport.id, view, uf:filters.uf, year, month, municipalityCode:filters.municipalityCode, municipalityName:filters.municipalityName, ...(activeReport.system === 'pqavs' || activeReport.id === 'cnes-salas-imunizacao' ? { reportFilters:Object.fromEntries(Object.entries(filterDefinitions).map(([type, definition]) => [type, filters[definition.field]])) } : {}), ...(activeReport.system === 'sinasc' ? { sinascFilters:Object.fromEntries(Object.entries(filterDefinitions).map(([type, definition]) => [type, filters[definition.field]])), ...(view === 'detail' ? { establishmentCode:cnes } : {}) } : {}), ...(activeReport.id === 'sim-mortalidade' ? { simFilters:Object.fromEntries(Object.entries(filterDefinitions).map(([type, definition]) => [type, filters[definition.field]])), ...(view === 'detail' ? { weekIndex:Number(cnes), causeCode:activeSimCauseCode } : {}) } : {}), ...(activeReport.id === 'sim-mortalidade-infantil' ? { simInfantFilters:Object.fromEntries(Object.entries(filterDefinitions).map(([type, definition]) => [type, filters[definition.field]])) } : {}), ...(activeReport.id === 'sinan-saude-trabalhador' && view === 'detail' ? { agravoCode:cnes } : {}), ...(activeReport.system === 'sinan' ? { cnesManagementCode:filters.cnesManagementCode, cnesNatureGroupCode:filters.cnesNatureGroupCode, ...(view === 'detail' && activeReport.id !== 'sinan-saude-trabalhador' ? { weekIndex:Number(cnes) } : {}) } : ['sim','srag'].includes(activeReport.system) && view === 'detail' ? { weekIndex:Number(cnes) } : {}) });
      if (job.done && job.result) return stampMonthlyResult(job.result, year, month);
      if (!job.job_id) throw new Error(`O TabulaSUS não retornou uma consulta válida ao ${activeReport.systemCode}.`);
      const jobId = job.job_id;
      while (true) {
        setLoader(true, job.stage || 'Consultando os dados públicos', `${monthNames[month - 1]} de ${year} · ${job.message || job.stage || `Processando o arquivo anual do ${activeReport.systemCode}.`}`, null, true);
        await new Promise((resolve) => setTimeout(resolve, 850));
        job = await reportJobStatus('tabulate_status', jobId);
        if (job.status === 'error') throw new Error(job.message || `Não foi possível consultar ${monthNames[month - 1]} de ${year} no SINAN.`);
        if (job.status === 'done') {
          if (!job.result?.ok) throw new Error(job.result?.error || `A consulta de ${monthNames[month - 1]} de ${year} não foi concluída.`);
          return stampMonthlyResult(job.result, year, month);
        }
      }
    }
    const filesByKind = await findOrDownloadReportFiles(year, month, filters.uf, view);
    const dbfPaths = {};
    const { kinds } = reportKindsForView(view);
    for (const kind of kinds) {
      if (filesByKind[kind]) dbfPaths[kind] = await ensureConverted(filesByKind[kind]);
    }
    const sourceKind = activeReport.tableMode === 'occupancy' && view === 'services' ? 'SP' : activeReport.kind;
    const file = filesByKind[sourceKind];
    const dbfPath = dbfPaths[sourceKind];
    const filterDescription = [filters.municipalityName, ...Object.values(filterDefinitions).filter((definition) => filters[definition.nameField].length).map((definition) => summarizeSelectedNames(filters[definition.nameField]))].filter(Boolean).join(' · ');
    const detailLabel = view === 'services' ? `os serviços profissionais da AIH ${aih}` : `${activeReport.detailPrefix || 'as AIHs'} do CNES ${cnes}`;
    const monthProgress = Math.round(monthIndex / monthCount * 100);
    setLoader(true, `Preparando competência ${monthIndex + 1} de ${monthCount}`, view === 'summary' ? `${monthNames[month - 1]} de ${year} · ${filterDescription || stateNames[filters.uf]} · agrupando os valores por estabelecimento.` : `${monthNames[month - 1]} de ${year} · consultando ${detailLabel}.`, monthProgress);
    const sourcePaths = {};
    if (activeReport.id === 'sih-rd-rejeicoes' || (activeReport.id === 'sih-rd-ocupacao' && view !== 'services')) {
      sourcePaths.rejectedPath = filesByKind.RJ.path;
      sourcePaths.rejectedDbfPath = dbfPaths.RJ;
      if (filesByKind.ER) {
        sourcePaths.errorPath = filesByKind.ER.path;
        sourcePaths.errorDbfPath = dbfPaths.ER;
      }
    } else if (activeReport.alwaysOptionalKinds) {
      sourcePaths.extraSources = activeReport.alwaysOptionalKinds.filter((kind) => filesByKind[kind] && dbfPaths[kind]).map((kind) => ({ kind, path:filesByKind[kind].path, dbfPath:dbfPaths[kind] }));
    } else if (activeReport.id === 'sih-rd-ocupacao' && view === 'services') {
      sourcePaths.professionalPath = filesByKind.SP.path;
      sourcePaths.professionalDbfPath = dbfPaths.SP;
    }
    let job = await api({ action:'tabulate_start', path:file.path, dbfPath, ...sourcePaths, predefinedReport:activeReport.id, predefinedView:view, ...filters, ...((view === 'detail' || view === 'services') && activeReport.id !== 'sia-pa-procedimentos' ? { establishmentCode:cnes } : {}), ...(activeReport.id === 'sia-pa-procedimentos' && view === 'detail' ? { procedureCode:cnes } : {}), ...(view === 'services' ? { aih } : {}), ...(activeReport.id === 'sih-rd-fluxo' && view === 'detail' ? { originMunicipalityCode:activeOriginCode, destinationMunicipalityCode:activeDestinationCode } : {}) });
    if (job.done && job.result) return stampMonthlyResult(job.result, year, month);
    if (!job.job_id) throw new Error('O TabulaSUS não retornou uma tarefa de tabulação válida.');
    const tabulationJobId = job.job_id;
    while (true) {
      const localProgress = Math.max(0, Math.min(100, Number(job.progress) || 1));
      setLoader(true, job.stage || `Montando competência ${monthIndex + 1} de ${monthCount}`, `${monthNames[month - 1]} de ${year} · ${job.message || `Aplicando os filtros selecionados · ${stateNames[filters.uf]}.`}`, Math.min(99, (monthIndex + localProgress / 100) / monthCount * 100));
      await new Promise((resolve) => setTimeout(resolve, 850));
      job = await reportJobStatus('tabulate_status', tabulationJobId);
      if (job.status === 'error') throw new Error(job.message || `Não foi possível tabular ${monthNames[month - 1]} de ${year}.`);
      if (job.status === 'done') {
        if (!job.result?.ok) throw new Error(job.result?.error || `O resultado de ${monthNames[month - 1]} de ${year} não foi concluído.`);
        return stampMonthlyResult(job.result, year, month);
      }
    }
  }

  const monthlyReportCache = new Map();
  let reportRunning = false;
  async function runReport(view = 'summary', cnes = '', updateUrl = true, aih = '', monthList = null, route = null) {
    if (reportRunning) return;
    const year = Number(yearSelect.value) || activeYear;
    let requestedMonths = [...new Set((monthList == null ? (view === 'services' ? [activeMonth] : (reportMonths.length ? reportMonths : selectedMonths())) : monthList).map(Number).filter((month) => month >= 1 && month <= 12))].sort((a, b) => a - b);
    if (!year || !requestedMonths.length) return;
    const filters = selectedFilters();
    if (activeReport.remoteSource && !/^\d{6}$/.test(filters.municipalityCode)) {
      await openReportSetup(filters);
      setAvailability(activeReport.missingMunicipalityMessage || activeReport.system === 'sim' ? activeReport.missingMunicipalityMessage || 'Selecione o município para continuar.' : activeReport.system === 'sinasc' ? 'Selecione o município onde ocorreram os nascimentos.' : activeReport.system === 'srag' ? 'Selecione o município de residência para continuar.' : 'Selecione o município onde as notificações foram registradas para continuar.', 'error');
      return;
    }
    const requestedCount = requestedMonths.length;
    requestedMonths = allowedMonths(requestedMonths, year, selectedUf()).sort((a, b) => a - b);
    if (requestedCount > 1 && requestedMonths.length === 1) setSelectedMonths(requestedMonths);
    if (view === 'summary' || view === 'full') reportMonths = [...requestedMonths];
    activeYear = year; activeMonths = requestedMonths; activeMonth = requestedMonths.at(-1); activeView = view; activeCnes = cnes; activeAih = aih;
    activeOriginCode = activeReport.id === 'sih-rd-fluxo' && view === 'detail' ? String(route?.originCode || '').replace(/\D/g, '').slice(0, 6) : '';
    activeDestinationCode = activeReport.id === 'sih-rd-fluxo' && view === 'detail' ? String(route?.destinationCode || '').replace(/\D/g, '').slice(0, 6) : '';
    const rawSimCauseCode = String(route?.causeCode || '').trim().toUpperCase();
    activeSimCauseCode = activeReport.id === 'sim-mortalidade' && view === 'detail'
      ? (rawSimCauseCode.normalize('NFD').replace(/[\u0300-\u036f]/g, '').includes('NAO INFORMADO') ? 'NI' : rawSimCauseCode.replace(/[^A-Z0-9]/g, '').slice(0, 3))
      : '';
    resetTableViewState();
    $('reportSearch').value = '';
    showNotice('');
    resultPanel.hidden = true;
    empty.hidden = true;
    openButton.disabled = true;
    const setupSelects = [ufSelect, municipalitySelect, yearSelect, monthSelect, addFilterSelect, ...addedFilterRows.querySelectorAll('select')];
    for (const select of setupSelects) select.disabled = true;
    updateMonthPicker();
    if (updateUrl) routeUrl(view, cnes, aih, requestedMonths, { causeCode:activeSimCauseCode });
    const cached = cachedResult(view, cnes, aih, requestedMonths);
    if (cached) {
      activeResult = cached; allRows = cached.rows || [];
      restoreTableDefaults();
      setLoader(false); renderTable();
      for (const select of setupSelects) select.disabled = false;
      updateMonthPicker();
      updateOpenButton(); return;
    }

    reportRunning = true;
    $('editReportCriteria').disabled = true;
    $('backToCatalog').disabled = true;
    if (activeReport.remoteSource) {
      downloadQueue.hidden = true;
      downloadTasks.clear();
    } else beginDownloadQueue(year, requestedMonths, view);
    const monthlyResults = [];
    let accumulatedRows = 0;
    try {
      for (const [index, month] of requestedMonths.entries()) {
        const key = resultKey(view, cnes, aih, [month]);
        const cachedMonth = monthlyReportCache.get(key);
        if (cachedMonth && !activeReport.remoteSource) {
          for (const kind of reportKindsForView(view).kinds) updateDownloadTask(year, month, kind, 'reused');
        }
        const monthResult = cachedMonth || await tabulateReportMonth(view, cnes, aih, filters, year, month, index, requestedMonths.length);
        monthlyReportCache.set(key, monthResult);
        while (monthlyReportCache.size > 12) monthlyReportCache.delete(monthlyReportCache.keys().next().value);
        accumulatedRows += monthResult.rows?.length || 0;
        if (accumulatedRows > 200000) throw new Error('O recorte ultrapassa 200 mil linhas. Selecione menos meses ou aplique mais filtros para abrir a tabela com segurança.');
        monthlyResults.push(monthResult);
      }
      activeResult = combineMonthlyResults(monthlyResults, requestedMonths, year);
      rememberResult(view, cnes, activeResult, aih, requestedMonths);
      allRows = activeResult.rows || [];
      restoreTableDefaults();
      setLoader(false);
      renderTable();
      setAvailability(activeReport.remoteSource ? `${formatCompetencies(requestedMonths, year)} · consulta concluída com dados públicos do ${activeReport.systemCode}.` : `${formatCompetencies(requestedMonths, year)} · resultado pronto neste computador.`, 'good');
    } catch (error) {
      const completed = monthlyResults.length;
      const failedMonth = requestedMonths[completed] || requestedMonths.at(-1);
      const cause = String(error?.message || 'A fonte não retornou o motivo da falha.');
      const failure = `Falha em ${monthNames[failedMonth - 1]} de ${year}: ${cause} ${completed} de ${requestedMonths.length} competências concluídas. Ao tentar novamente, os meses concluídos serão reaproveitados.`;
      showReportFailure(new Error(failure));
    } finally {
      reportRunning = false;
      $('editReportCriteria').disabled = false;
      $('backToCatalog').disabled = false;
      for (const select of setupSelects) select.disabled = false;
      monthSelect.disabled = ![...monthSelect.options].some((option) => Number(option.value) >= 1 && Number(option.value) <= 12);
      updateMonthPicker();
      updateOpenButton();
    }
  }

  function exportCsv() {
    if (!activeResult) return;
    const rows = visibleRows();
    if (activeReport.id === 'pqavs-aplicacoes-estabelecimento') {
      const matrix = pniFacilityMatrixData(rows);
      const csvRows = [[
        'Estabelecimento', 'CNES', 'Bairro da unidade · CNES',
        ...matrix.vaccines.map((vaccine) => `${vaccine.code ? `${vaccine.code} · ` : ''}${vaccine.name}`)
      ]];
      for (const facility of matrix.facilities) csvRows.push([
        facility.name, facility.cnes, facility.neighborhood === 'Não informado no CNES' ? '' : facility.neighborhood,
        ...matrix.vaccines.map((vaccine) => String(facility.dosesByVaccine.get(vaccine.key) || 0))
      ]);
      csvRows.push(['Total do recorte', '', '', ...matrix.vaccines.map((vaccine) => String(matrix.facilities.reduce((sum, facility) => sum + (facility.dosesByVaccine.get(vaccine.key) || 0), 0)))]);
      const escape = (value) => `"${String(value ?? '').replaceAll('"', '""')}"`;
      const csv = '\uFEFF' + csvRows.map((row) => row.map(escape).join(';')).join('\r\n');
      const blob = new Blob([csv], { type:'text/csv;charset=utf-8' });
      const url = URL.createObjectURL(blob);
      const link = document.createElement('a');
      const scope = [activeResult.uf, activeResult.municipalityCode || 'UF'].filter(Boolean).join('-');
      link.href = url; link.download = `TabulaSUS-${activeResult.report || activeReport.id}-${scope}-${activeYear}-matriz.csv`;
      document.body.append(link); link.click(); link.remove(); URL.revokeObjectURL(url);
      return;
    }
    const columns = tableColumns().filter((column) => column.kind !== 'action');
    const metrics = activeResult.metrics || [];
    const customTotals = activeReport.tableMode === 'occupancy' ? occupancyTotalsFor(rows) : null;
    const csvRows = [columns.map((column) => column.label)];
    for (const row of rows) csvRows.push(columns.map((column) => {
      if (activeReport.id === 'sinan-saude-trabalhador' && row.available === false && column.metricId) return 'Não publicado';
      return column.metricId ? `${column.type === 'currency' ? 'R$ ' : ''}${formatNumber(rawColumnValue(row, column), column.decimals)}` : columnDisplayValue(row, column);
    }));
    const totals = totalsFor(rows, metrics);
    const totalRow = columns.map((column, index) => {
      if (column.metricId) {
        const metricIndex = metrics.findIndex((metric) => metric.id === column.metricId);
        if (metricIndex >= 0) return `${column.type === 'currency' ? 'R$ ' : ''}${formatScaled(totals[metricIndex], metrics[metricIndex].decimals)}`;
      }
      if (customTotals && column.totalField) {
        const raw = Object.prototype.hasOwnProperty.call(customTotals, column.totalField) ? customTotals[column.totalField] : rows.reduce((sum, row) => sum + (Number(String(row[column.totalField] ?? '').replace(',', '.')) || 0), 0);
        const formatted = raw == null ? '' : formatNumber(raw, column.decimals);
        return column.type === 'currency' && formatted ? `R$ ${formatted}` : column.type === 'percent' && formatted ? `${formatted}%` : formatted;
      }
      return index === 0 ? 'Total visível' : '';
    });
    csvRows.push(totalRow);
    const escape = (value) => `"${String(value ?? '').replaceAll('"', '""')}"`;
    const csv = '\uFEFF' + csvRows.map((row) => row.map(escape).join(';')).join('\r\n');
    const blob = new Blob([csv], { type: 'text/csv;charset=utf-8' });
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    const scope = [activeResult.uf, activeResult.municipalityCode || 'UF'].filter(Boolean).join('-');
    const periodToken = activeMonths.length === 12 ? 'anual' : activeMonths.map((month) => String(month).padStart(2, '0')).join('-');
    link.href = url; link.download = `TabulaSUS-${activeResult.report || activeReport.id}-${scope}-${activeYear}-${periodToken}.csv`;
    document.body.append(link); link.click(); link.remove(); URL.revokeObjectURL(url);
  }

  function setYears() {
    const current = new Date().getFullYear();
    yearSelect.replaceChildren();
    const firstYear = activeReport.firstYear || (activeReport.remoteSource ? 2000 : 2008);
    for (let year = current; year >= firstYear; year -= 1) yearSelect.add(new Option(String(year), String(year)));
    yearSelect.disabled = false;
    yearSelect.value = String(linkedYear >= firstYear && linkedYear <= current ? linkedYear : current);
  }

  async function generateConfiguredReport() {
    const year = Number(yearSelect.value);
    const months = selectedMonths();
    if (!year || !months.length) {
      setAvailability('Escolha pelo menos uma competência disponível antes de gerar o relatório.', 'error');
      return;
    }
    if (activeReport.remoteSource && !/^\d{6}$/.test(activeReport.fixedMunicipalityCode || municipalitySelect.value)) {
      setAvailability(activeReport.missingMunicipalityMessage || activeReport.system === 'sinan' ? activeReport.missingMunicipalityMessage || 'Selecione o município para continuar.' : activeReport.system === 'sinasc' ? 'Selecione o município onde ocorreram os nascimentos.' : activeReport.system === 'srag' ? 'Selecione o município de residência.' : 'Selecione o município onde as notificações foram registradas.', 'error');
      if (!activeReport.fixedMunicipalityCode) municipalitySelect.focus();
      return;
    }
    reportMonths = months;
    if (setupDialog.open) setupDialog.close();
    setPageView('report', false);
    clearPreviousResult();
    await runReport(defaultReportView(), '', true, '', months);
  }

  const catalogSearch = $('catalogSearch');
  const catalogCards = [...document.querySelectorAll('.predefined-card[data-report], .predefined-card[data-catalog-link]')];
  const catalogCategoryFilter = $('catalogCategoryFilter');
  const catalogIndicatorFilter = $('catalogIndicatorFilter');
  const catalogSort = $('catalogSort');
  const normalizeCatalogText = (value) => String(value || '').normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLocaleLowerCase('pt-BR').trim();
  const catalogCategoryNames = {
    ambiental: 'Vigilância ambiental',
    ambulatorial: 'Produção ambulatorial',
    hospitalar: 'Produção hospitalar',
    'materno-infantil': 'Materno-infantil',
    mortalidade: 'Mortalidade',
    vigilancia: 'Vigilância em saúde'
  };
  const catalogOriginalIndex = new Map(catalogCards.map((card, index) => [card, index]));

  const indicatorOptions = new Map();
  for (const card of catalogCards) {
    const indicator = card.dataset.pqavsIndicator;
    if (!indicator || indicatorOptions.has(indicator)) continue;
    const indicatorLabel = card.querySelector('.predefined-card-indicator')?.textContent.trim() || `Indicador ${String(indicator).padStart(2, '0')}`;
    const title = card.querySelector('h3')?.textContent.trim();
    indicatorOptions.set(indicator, `${indicatorLabel}${title ? ` · ${title}` : ''}`);
  }
  if (catalogIndicatorFilter) {
    for (const [value, label] of [...indicatorOptions].sort((a, b) => Number(a[0]) - Number(b[0]))) {
      const option = document.createElement('option');
      option.value = value;
      option.textContent = label;
      catalogIndicatorFilter.append(option);
    }
  }

  for (const card of catalogCards) {
    if (!card.querySelector('.predefined-row-icon')) {
      const icon = document.createElement('span');
      icon.className = 'predefined-row-icon';
      icon.setAttribute('aria-hidden', 'true');
      icon.innerHTML = '<span class="brand-icon-grid" aria-hidden="true"><i></i><i></i><i></i><i></i></span>';
      card.prepend(icon);
    }
    const openLabel = card.querySelector('.predefined-card-open');
    const labelNode = openLabel && [...openLabel.childNodes].find((node) => node.nodeType === Node.TEXT_NODE);
    if (labelNode) labelNode.textContent = 'Ver detalhes ';
  }

  function updateCatalogCounts() {
    const visibleCards = catalogCards.filter((card) => !card.hidden);
    const count = visibleCards.length;
    $('catalogCount').textContent = `${count} ${count === 1 ? 'relatório encontrado' : 'relatórios encontrados'}`;
    const visibleIndicators = new Set(visibleCards.map((card) => card.dataset.pqavsIndicator).filter(Boolean)).size;
    $('catalogIndicatorCount').textContent = `${visibleIndicators} ${visibleIndicators === 1 ? 'indicador' : 'indicadores'} PQA-VS 2025`;
    $('catalogNoResults').hidden = count > 0;
  }

  function catalogRelevance(card, query) {
    if (!query) return 0;
    const title = normalizeCatalogText(card.querySelector('h3')?.textContent);
    const content = normalizeCatalogText(card.textContent);
    if (title === query) return 0;
    if (title.startsWith(query)) return 1;
    if (title.includes(query)) return 2;
    return content.includes(query) ? 3 : 4;
  }

  function applyCatalogFilters() {
    const query = normalizeCatalogText(catalogSearch?.value);
    const category = catalogCategoryFilter?.value || '';
    const indicator = catalogIndicatorFilter?.value || '';
    const sort = catalogSort?.value || 'relevance';
    for (const card of catalogCards) {
      const matchesQuery = !query || normalizeCatalogText(card.textContent).includes(query);
      const matchesCategory = !category || card.dataset.category === category;
      const matchesIndicator = !indicator || card.dataset.pqavsIndicator === indicator;
      card.hidden = !(matchesQuery && matchesCategory && matchesIndicator);
    }

    const sorted = [...catalogCards].sort((a, b) => {
      const titleA = a.querySelector('h3')?.textContent.trim() || '';
      const titleB = b.querySelector('h3')?.textContent.trim() || '';
      if (sort === 'title-asc') return titleA.localeCompare(titleB, 'pt-BR', { sensitivity: 'base', numeric: true });
      if (sort === 'title-desc') return titleB.localeCompare(titleA, 'pt-BR', { sensitivity: 'base', numeric: true });
      if (sort === 'category') {
        const categoryA = catalogCategoryNames[a.dataset.category] || a.dataset.category || '';
        const categoryB = catalogCategoryNames[b.dataset.category] || b.dataset.category || '';
        return categoryA.localeCompare(categoryB, 'pt-BR', { sensitivity: 'base' }) || titleA.localeCompare(titleB, 'pt-BR', { sensitivity: 'base' });
      }
      return catalogRelevance(a, query) - catalogRelevance(b, query) || catalogOriginalIndex.get(a) - catalogOriginalIndex.get(b);
    });
    const grid = document.querySelector('.predefined-card-grid');
    if (grid) grid.append(...sorted);
    updateCatalogCounts();
  }

  $('catalogSearchForm')?.addEventListener('submit', (event) => {
    event.preventDefault();
    applyCatalogFilters();
  });
  catalogSearch?.addEventListener('input', applyCatalogFilters);
  catalogCategoryFilter?.addEventListener('change', applyCatalogFilters);
  catalogIndicatorFilter?.addEventListener('change', applyCatalogFilters);
  catalogSort?.addEventListener('change', applyCatalogFilters);
  $('catalogClearFilters')?.addEventListener('click', () => {
    if (catalogSearch) catalogSearch.value = '';
    if (catalogCategoryFilter) catalogCategoryFilter.value = '';
    if (catalogIndicatorFilter) catalogIndicatorFilter.value = '';
    if (catalogSort) catalogSort.value = 'relevance';
    applyCatalogFilters();
    catalogSearch?.focus();
  });
  applyCatalogFilters();
  for (const reportCard of document.querySelectorAll('.predefined-card[data-report]')) {
    const activate = async () => {
      const preferredUf = selectedUf();
      const reportId = reportCard.dataset.report;
      const activation = activateReport(reportId);
      if (!activation) return;
      if (!setupDialog.open) setupDialog.showModal();
      $('setupDefaultStatus').textContent = 'Preparando filtros do relatório…';
      $('saveSetupDefault').disabled = true;
      try {
        await activation;
        if (activeReport.id !== reportId) return;
        await loadReportDefaults(reportId);
      } catch (error) {
        $('setupDefaultStatus').textContent = 'Não foi possível carregar os filtros agora. Tente novamente.';
        $('saveSetupDefault').disabled = false;
        setAvailability(error.message || 'Não foi possível preparar os filtros do relatório.', 'error');
        return;
      }
      if (activeReport.id !== reportId) return;
      const preferred = applySetupPreference(preferredUf);
      if (linkedMunicipality && linkedMunicipality.startsWith(stateCodes[selectedUf()])) preferred.municipalityCode = linkedMunicipality;
      const managerDefinition = filterDefinitions.manager;
      const preferredManagers = linkedManagerValues.length ? linkedManagerValues : linkedManagerCode ? [linkedManagerCode] : [];
      if (preferredManagers.length && managerDefinition) preferred[managerDefinition.field] = preferredManagers;
      applyGlobalManagerPreference(preferred, params);
      await openReportSetup(preferred);
    };
    reportCard.addEventListener('click', activate);
    reportCard.addEventListener('keydown', (event) => {
      if (event.target !== reportCard || !['Enter', ' '].includes(event.key)) return;
      event.preventDefault();
      activate();
    });
  }
  $('backToCatalog').addEventListener('click', () => returnToCatalog(true));
  $('editReportCriteria').addEventListener('click', () => openReportSetup());
  $('configureReportFromEmpty').addEventListener('click', () => openReportSetup());
  $('closeReportSetup').addEventListener('click', () => setupDialog.close());
  $('cancelReportSetup').addEventListener('click', () => setupDialog.close());
  $('saveSetupDefault').addEventListener('click', saveSetupDefault);
  $('clearSetupDefault').addEventListener('click', clearSetupDefault);
  $('saveTableDefault').addEventListener('click', saveTableDefault);
  $('clearTableDefault').addEventListener('click', clearTableDefault);
  openButton.addEventListener('click', generateConfiguredReport);
  function clearPreviousResult() {
    resultPanel.hidden = true;
    activeResult = null;
    allRows = [];
    results.clear();
    resetTableViewState();
    showNotice('');
    empty.hidden = false;
    $('reportEmpty').querySelector('strong').textContent = 'Configure o recorte do relatório';
    $('reportEmptyMessage').textContent = activeReport.emptyMessage;
  }
  yearSelect.addEventListener('change', async () => {
    // Keep the months already chosen; only months that do not exist in the new year are dropped.
    await refreshCompetencies(Number(yearSelect.value), selectedMonths(), selectedUf());
    updateScopeDescription();
  });
  ufSelect.addEventListener('change', async () => {
    const preferred = selectedFilters();
    const preferredMonths = selectedMonths();
    updateScopeDescription();
    // A new state must not inherit the previous state's municipality, but keeps the chosen months.
    preferred.municipalityCode = '';
    await Promise.all([refreshCompetencies(Number(yearSelect.value), preferredMonths, selectedUf()), loadOptionalFilters(selectedUf(), preferred)]);
    updateScopeDescription();
  });
  municipalitySelect.addEventListener('change', () => {
    const preferred = selectedFilters();
    renderAdditionalFilterRows(preferred);
    updateOpenButton();
  });
  monthSelect.addEventListener('change', () => {
    updateMonthPicker();
    updateScopeDescription();
    updateOpenButton();
  });
  monthPickerTrigger.addEventListener('click', () => {
    const opening = monthPickerMenu.hidden;
    monthPickerMenu.hidden = !opening;
    monthPickerTrigger.setAttribute('aria-expanded', String(opening));
  });
  monthPickerTrigger.addEventListener('keydown', (event) => {
    if (event.key !== 'Escape' || monthPickerMenu.hidden) return;
    event.preventDefault();
    closeMonthPicker(true);
  });
  monthPickerOptions.addEventListener('change', (event) => {
    if (!event.target.matches('input[type="checkbox"]')) return;
    const month = Number(event.target.value);
    const current = selectedMonths().filter((item) => item !== month);
    setSelectedMonths(event.target.checked ? [...current, month] : current);
  });
  $('selectAllReportMonths').addEventListener('click', () => setSelectedMonths([...monthSelect.options].map((option) => Number(option.value))));
  $('clearReportMonths').addEventListener('click', () => setSelectedMonths([]));
  monthPickerMenu.addEventListener('keydown', (event) => {
    if (event.key === 'Escape') {
      event.preventDefault();
      closeMonthPicker(true);
    }
  });
  document.addEventListener('pointerdown', (event) => {
    if (!monthPicker.contains(event.target)) closeMonthPicker();
  });
  addFilterSelect.addEventListener('change', () => {
    const preferred = selectedFilters();
    const type = addFilterSelect.value;
    if (type && filterDefinitions[type] && !activeFilterTypes.includes(type)) activeFilterTypes.push(type);
    addFilterSelect.value = '';
    renderAdditionalFilterRows(preferred);
  });
  addedFilterRows.addEventListener('click', (event) => {
    const button = event.target.closest('[data-remove-filter]');
    if (!button) return;
    const preferred = selectedFilters();
    activeFilterTypes = activeFilterTypes.filter((type) => type !== button.dataset.removeFilter);
    renderAdditionalFilterRows(preferred);
  });
  $('reportSearch').addEventListener('input', () => { tablePage = 1; renderTable(); });
  $('pniFacilityFilters')?.addEventListener('input', (event) => {
    const search = event.target.closest('[data-pni-filter-search]');
    if (!search) return;
    const definition = pniFacilityFilterDefinitions.find((item) => item.id === search.dataset.pniFilterSearch);
    const details = search.closest('[data-pni-filter]');
    if (definition && details) pniFacilityDrawOptions(details, definition);
  });
  $('pniFacilityFilters')?.addEventListener('change', (event) => {
    const checkbox = event.target.closest('[data-pni-filter-option]');
    if (!checkbox) return;
    const field = checkbox.dataset.pniFilterOption;
    const options = pniFacilityOptions(field);
    const selected = new Set(pniFacilityFilterSelections.get(field) || options.map((option) => option.value));
    if (checkbox.checked) selected.add(checkbox.value); else selected.delete(checkbox.value);
    if (selected.size >= options.length) pniFacilityFilterSelections.delete(field);
    else pniFacilityFilterSelections.set(field, selected);
    const definition = pniFacilityFilterDefinitions.find((item) => item.id === field);
    if (definition) pniFacilityUpdateFilterSummary(checkbox.closest('[data-pni-filter]'), field, options, true);
    tablePage = 1; renderTable();
  });
  $('pniFacilityFilters')?.addEventListener('click', (event) => {
    const button = event.target.closest('[data-pni-filter-action]');
    if (!button) return;
    event.preventDefault();
    const field = button.dataset.pniFilterField;
    const definition = pniFacilityFilterDefinitions.find((item) => item.id === field);
    const details = button.closest('[data-pni-filter]');
    if (!definition || !details) return;
    if (button.dataset.pniFilterAction === 'all') pniFacilityFilterSelections.delete(field);
    else pniFacilityFilterSelections.set(field, new Set());
    pniFacilityDrawOptions(details, definition);
    tablePage = 1; renderTable();
  });
  $('pniFacilityClearFilters')?.addEventListener('click', () => {
    pniFacilityFilterSelections.clear();
    $('reportSearch').value = '';
    for (const definition of pniFacilityFilterDefinitions) {
      const details = $('pniFacilityFilters')?.querySelector(`[data-pni-filter="${definition.id}"]`);
      if (details) pniFacilityDrawOptions(details, definition);
    }
    tablePage = 1; renderTable();
  });
  $('reportPagePrevious')?.addEventListener('click', () => { tablePage = Math.max(1, tablePage - 1); renderTable(); });
  $('reportPageNext')?.addEventListener('click', () => { tablePage += 1; renderTable(); });
  $('reportPageSize')?.addEventListener('change', (event) => { tablePageSize = Math.max(1, Number(event.currentTarget.value) || 100); tablePage = 1; renderTable(); });
  $('reportHeader').addEventListener('click', (event) => {
    const trigger = event.target.closest('[data-column-filter]');
    if (!trigger) return;
    event.stopPropagation();
    const column = tableColumns().find((item) => item.id === trigger.dataset.columnFilter);
    if (column) openColumnFilterMenu(column, trigger);
  });
  document.addEventListener('click', () => closeColumnFilterMenu());
  document.addEventListener('keydown', (event) => { if (event.key === 'Escape') closeColumnFilterMenu(); });
  window.addEventListener('resize', closeColumnFilterMenu);
  window.addEventListener('scroll', positionColumnFilterMenu, true);
  $('exportReport').addEventListener('click', exportCsv);
  $('reportRows').addEventListener('click', (event) => {
    const button = event.target.closest('.report-detail-button');
    if (!button) return;
    if (button.dataset.action === 'services' && button.dataset.aih) runReport('services', button.dataset.cnes, true, button.dataset.aih, [Number(button.dataset.month) || activeMonth]);
    else if (button.dataset.action === 'flow-detail') runReport('detail', button.dataset.cnes, true, '', reportMonths, { originCode:button.dataset.originCode, destinationCode:button.dataset.destinationCode });
    else if (button.dataset.action === 'sim-detail' && button.dataset.week) runReport('detail', button.dataset.week, true, '', [Number(button.dataset.month) || activeMonth], { causeCode:button.dataset.cause || '' });
    else if (!button.dataset.cnes) return;
    else if (activeReport.monthlyDetail) runReport('detail', button.dataset.cnes, true, '', [Number(button.dataset.month) || activeMonth]);
    else runReport('detail', button.dataset.cnes, true, '', reportMonths);
  });
  $('backToSummary').addEventListener('click', () => {
    if (activeView === 'services') {
      const cachedDetail = cachedResult('detail', activeCnes, '', reportMonths);
      if (cachedDetail) {
        activeMonths = [...reportMonths]; activeMonth = activeMonths.at(-1) || activeMonth; routeUrl('detail', activeCnes, '', activeMonths); activeView = 'detail'; activeAih = ''; activeResult = cachedDetail; allRows = cachedDetail.rows || []; $('reportSearch').value = ''; resetTableViewState(); restoreTableDefaults(); renderTable();
      } else runReport('detail', activeCnes, true, '', reportMonths);
      return;
    }
    const returnView = activeReport.id === 'sinan-saude-trabalhador' ? 'summary' : ['sinasc','sim'].includes(activeReport.system) ? 'full' : 'summary';
    const cached = cachedResult(returnView, '', '', reportMonths);
    if (cached) {
      activeMonths = [...reportMonths]; activeMonth = activeMonths.at(-1) || activeMonth; activeOriginCode = ''; activeDestinationCode = ''; activeSimCauseCode = ''; routeUrl(returnView, '', '', activeMonths); activeView = returnView; activeCnes = ''; activeAih = ''; activeResult = cached; allRows = cached.rows || []; $('reportSearch').value = ''; resetTableViewState(); restoreTableDefaults(); renderTable();
    } else runReport(returnView, '', true, '', reportMonths);
  });
  window.addEventListener('popstate', async () => {
    const current = new URLSearchParams(location.search);
    const year = Number(current.get('ano'));
    const months = [...new Set(current.getAll('mes').map(Number).filter((month) => month >= 1 && month <= 12))].sort((a, b) => a - b);
    const cnes = (current.get('cnes') || '').replace(/\D/g, '').slice(0, current.get('relatorio') === 'sia-pa-procedimentos' ? 10 : 7);
    const routeAgravoCode = String(current.get('agravo') || '').toUpperCase();
    const agravoCode = current.get('relatorio') === 'sinan-saude-trabalhador' && sinanWorkhealthAgravoCodes.has(routeAgravoCode) ? routeAgravoCode : '';
    const aih = (current.get('aih') || '').replace(/\D/g, '').slice(0, 13);
    const originCode = (current.get('origem') || '').replace(/\D/g, '').slice(0, 6);
    const destinationCode = (current.get('destino') || '').replace(/\D/g, '').slice(0, 6);
    const causeCode = (current.get('causa') || '').toUpperCase().replace(/[^A-Z0-9]/g, '').slice(0, 3);
    const requestedId = current.get('relatorio') === 'sia-pa-belem' ? 'sia-pa-producao' : (current.get('relatorio') || 'sia-pa-producao');
    activateReport(reportConfigurations[requestedId] ? requestedId : 'sia-pa-producao');
    await loadReportDefaults(activeReport.id);
    const wantsReport = Object.prototype.hasOwnProperty.call(reportConfigurations, requestedId) || current.get('relatorio') === 'sia-pa-belem' || Boolean(year && months.length) || Boolean(cnes) || Boolean(aih);
    if (!wantsReport) { returnToCatalog(false); return; }
    const uf = String(current.get('uf') || 'PA').toUpperCase();
    const hasExplicitScope = current.has('uf') || current.has('municipio') || Object.values(filterDefinitions).some((definition) => current.has(definition.queryKey));
    const preferred = !year && !months.length && !hasExplicitScope ? applySetupPreference(uf) : filtersFromParams(current);
    if (hasExplicitScope || year || months.length) setUfOptions(uf);
    if (!year || !months.length) {
      setPageView('catalog', false);
      await openReportSetup(preferred);
      return;
    }
    setPageView('report', false);
    if (yearSelect.value !== String(year)) yearSelect.value = String(year);
    await prepareReportControls(preferred);
    updateScopeDescription();
    yearSelect.value = String(year);
    const availableMonths = [...monthSelect.options].map((option) => Number(option.value)).filter((month) => month >= 1 && month <= 12);
    setMonthOptions([...new Set([...availableMonths, ...months])], months);
    reportMonths = [...months];
    await runReport(aih ? 'services' : agravoCode ? 'detail' : cnes ? 'detail' : defaultReportView(), agravoCode || cnes, false, aih, months, { originCode, destinationCode, causeCode });
  });

  async function init() {
    activateReport(activeReport.id);
    if (linkedReport || linkedYear || linkedCnes || linkedAgravoCode) {
      await loadReportDefaults(activeReport.id);
    }
    const hasExplicitScope = params.has('uf') || params.has('municipio') || params.has('gestor') || Boolean(linkedMunicipality || linkedManagerCode) || Object.values(filterDefinitions).some((definition) => params.has(definition.queryKey));
    const initialPreferred = linkedReport && !linkedYear && !linkedMonths.length && !hasExplicitScope ? applySetupPreference(linkedUf) : linkedFilters;
    if (hasExplicitScope || linkedYear || linkedMonths.length || !linkedReport) setUfOptions(linkedUf);
    setYears();
    updateScopeDescription();
    if (!linkedReport && !(linkedYear && linkedMonths.length) && !linkedCnes && !linkedAgravoCode) { setPageView('catalog', false); return; }
    if (linkedYear && linkedMonths.length) {
      setPageView('report', false);
      empty.hidden = true;
      showNotice('');
      setLoader(true, 'Preparando o relatório', 'Consultando as competências e conferindo os dados desta consulta.', null, true);
      try {
        await prepareReportControls(linkedFilters);
        updateScopeDescription();
        activeYear = linkedYear;
        const availableMonths = [...monthSelect.options].map((option) => Number(option.value)).filter((month) => month >= 1 && month <= 12);
        setMonthOptions([...new Set([...availableMonths, ...linkedMonths])], linkedMonths);
        reportMonths = [...linkedMonths];
        await runReport(linkedAih ? 'services' : linkedAgravoCode ? 'detail' : linkedCnes ? 'detail' : defaultReportView(), linkedAgravoCode || linkedCnes, false, linkedAih, linkedMonths, { originCode:linkedOriginCode, destinationCode:linkedDestinationCode, causeCode:params.get('causa') || '' });
      } catch (error) {
        showReportFailure(error);
      }
    } else await openReportSetup(initialPreferred);
  }

  init().catch((error) => {
    setLoader(false);
    if (linkedYear && linkedMonths.length) showReportFailure(error);
    setAvailability(error.message || 'Não foi possível iniciar as tabulações prontas.', 'error');
  });
})();
