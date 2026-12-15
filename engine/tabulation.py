"""Tabulação local de arquivos DATASUS usando definições oficiais do TabWin."""
from __future__ import annotations

import json, os, re, subprocess, tempfile, zipfile, secrets, threading, time, sys, mmap, hashlib, stat, calendar, csv, io, shutil, gzip, unicodedata
from datetime import date, timedelta
from email.utils import parsedate_to_datetime
import urllib.request, urllib.error, urllib.parse, xml.etree.ElementTree as ET, sqlite3
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import ExitStack, contextmanager
from ftplib import FTP
from collections import defaultdict
from decimal import Decimal, InvalidOperation
from itertools import product
from pathlib import Path, PurePosixPath, PureWindowsPath
from typing import Any

from official_source import download_file as portal_download_file, open_verified_https
from storage_lock import interprocess_lock
from sigtap import matching_codes as sigtap_matching_codes, procedure_metadata as sigtap_procedure_metadata

ROOT = Path(__file__).resolve().parents[1]
UPLOADS = Path(os.environ.get("TABWIN2_DATA_DIR", ROOT / "uploads")).expanduser().resolve()
UPLOADS.mkdir(parents=True, exist_ok=True)
VENDOR = Path(__file__).resolve().parent / "vendor"
FTP_BASE = "https://ftp.datasus.gov.br/dissemin/publicos"
AUX = {"SIA": f"{FTP_BASE}/SIASUS/200801_/Auxiliar/TAB_SIA.zip", "SIH": f"{FTP_BASE}/SIHSUS/200801_/Auxiliar/TAB_SIH.zip"}
DEF_MAP = {
 "PA":"Producao_Ambulatorial.DEF", "BI":"Producao_Ambulatorial.DEF", "AB":"APAC_Cirurgia_Bariatica.DEF",
 "ABO":"APAC_Pos_Cirurgia_Bariatica.def", "ACF":"APAC_Confeccao_de_Fistula.DEF", "AD":"APAC_Laudos_Diversos.DEF",
 "AM":"APAC_Medicamentos.DEF", "AMP":"APAC_Dados_Comuns.DEF", "AN":"APAC_Nefrologia.DEF", "AQ":"APAC_Quimioterapia.DEF",
 "AR":"APAC_Radioterapia.DEF", "ATD":"APAC_Tratamento_Dialitico.DEF", "PS":"RAAS_Psicossocial.def", "SAD":"Atencao_Domiciliar.def",
 "RD":"RD2008.DEF", "RJ":"RJ2008.DEF", "SP":"SP2008.DEF", "ER":"Motivo_de_Erro.DEF", "CH":"RD2008.DEF", "CM":"RD2008.DEF"
}
PREDEFINED_UF_CODES = {"RO":"11", "AC":"12", "AM":"13", "RR":"14", "PA":"15", "AP":"16", "TO":"17", "MA":"21", "PI":"22", "CE":"23", "RN":"24", "PB":"25", "PE":"26", "AL":"27", "SE":"28", "BA":"29", "MG":"31", "ES":"32", "RJ":"33", "SP":"35", "PR":"41", "SC":"42", "RS":"43", "MS":"50", "MT":"51", "GO":"52", "DF":"53"}
PREDEFINED_UF_NAMES = {"RO":"Rondônia", "AC":"Acre", "AM":"Amazonas", "RR":"Roraima", "PA":"Pará", "AP":"Amapá", "TO":"Tocantins", "MA":"Maranhão", "PI":"Piauí", "CE":"Ceará", "RN":"Rio Grande do Norte", "PB":"Paraíba", "PE":"Pernambuco", "AL":"Alagoas", "SE":"Sergipe", "BA":"Bahia", "MG":"Minas Gerais", "ES":"Espírito Santo", "RJ":"Rio de Janeiro", "SP":"São Paulo", "PR":"Paraná", "SC":"Santa Catarina", "RS":"Rio Grande do Sul", "MS":"Mato Grosso do Sul", "MT":"Mato Grosso", "GO":"Goiás", "DF":"Distrito Federal"}
PREDEFINED_FILTER_SPECS = (
    {"key":"manager","code":"managerCode","name":"managerName","label":"Gestor da produção","field":"PA_GESTAO","relation":"CNV/br_municgestor.CNV","width":6,"allLabel":"Todos os gestores","response":"managers","url":"gestor","stateScoped":True},
    {"key":"legalNature","code":"legalNatureCode","name":"legalNatureName","label":"Natureza jurídica","field":"PA_NAT_JUR","relation":"CNV/NATJUR.CNV","width":4,"allLabel":"Todas as naturezas jurídicas","response":"legalNatures","url":"natureza"},
    {"key":"managementType","code":"managementTypeCode","name":"managementTypeName","label":"Tipo de gestão","field":"PA_CONDIC","relation":"CNV/TP_GESTAO.CNV","width":2,"allLabel":"Todos os tipos de gestão","response":"managementTypes","url":"tipo_gestao"},
    {"key":"providerType","code":"providerTypeCode","name":"providerTypeName","label":"Tipo do prestador (público, privado etc.)","field":"PA_TIPPRE","relation":"CNV/TIPOPRES.CNV","width":2,"allLabel":"Todos os tipos de prestador","response":"providerTypes","url":"tipo_prestador"},
    {"key":"complexity","code":"complexityCode","name":"complexityName","label":"Complexidade do procedimento","field":"PA_NIVCPL","relation":"CNV/COMPLEX.CNV","width":1,"allLabel":"Todas as complexidades","response":"complexities","url":"complexidade"},
    {"key":"financing","code":"financingCode","name":"financingName","label":"Financiamento (MAC/FAEC)","field":"PA_TPFIN","relation":"CNV/FINANC.CNV","width":2,"allLabel":"Todos os financiamentos","response":"financings","url":"financiamento","auxiliaryRelation":True},
)
PREDEFINED_SIH_FILTER_SPECS = (
    {"key":"manager","label":"Gestor da produção","field":"UF_ZI","relation":"CNV/br_municgestor.cnv","width":6,"response":"managers","url":"gestor","stateScoped":True},
    {"key":"financing","label":"Financiamento (MAC/FAEC)","field":"FINANC","relation":"CNV/FINANC.CNV","width":2,"response":"financings","url":"financiamento"},
    {"key":"faecType","label":"Subtipo do FAEC","field":"FAEC_TP","relation":"CNV/TP_FINAN.CNV","width":6,"response":"faecTypes","url":"faec"},
    {"key":"complexity","label":"Complexidade","field":"COMPLEX","relation":"CNV/COMPLEX2.CNV","width":2,"response":"complexities","url":"complexidade"},
    {"key":"legalNature","label":"Natureza jurídica","field":"NAT_JUR","relation":"CNV/NATJUR.CNV","width":4,"response":"legalNatures","url":"natureza"},
    {"key":"providerNature","label":"Natureza do prestador","field":"NATUREZA","relation":"CNV/NATUREZA.CNV","width":2,"response":"providerNatures","url":"natureza_prestador"},
    {"key":"management","label":"Tipo de gestão","field":"GESTAO","relation":"CNV/GESTAO.CNV","width":1,"response":"managementTypes","url":"gestao"},
    {"key":"admissionType","label":"Caráter de atendimento","field":"CAR_INT","relation":"CNV/CARATEND.CNV","width":2,"response":"admissionTypes","url":"carater"},
)
PREDEFINED_SIH_OCCUPANCY_FILTER_SPECS = PREDEFINED_SIH_FILTER_SPECS + (
    {"key":"specialty","label":"Tipo de leito","field":"ESPEC","relation":"CNV/LEITOS.CNV","width":2,"response":"specialties","url":"especialidade"},
)
PREDEFINED_SIH_SP_FILTER_SPECS = (
    {"key":"manager","label":"Gestor da produção","field":"SP_GESTOR","relation":"CNV/br_municgestor.cnv","width":6,"response":"managers","url":"gestor","stateScoped":True},
    {"key":"professionalCbo","label":"CBO do profissional","field":"SP_PF_CBO","relation":"DBF/CBO.DBF","width":6,"response":"professionalCbos","url":"cbo"},
)
PREDEFINED_SIH_SP_CNES_FILTERS = (
    {"key":"cnesManagement","payload":"cnesManagementCode","name":"cnesManagementName","label":"Tipo de gestão · CNES","response":"cnesManagementTypes","source":"competence"},
    {"key":"cnesNatureGroup","payload":"cnesNatureGroupCode","name":"cnesNatureGroupName","label":"Natureza jurídica · grupo CNES","response":"cnesNatureGroups","source":"competence"},
    {"key":"cnesLegalNature","payload":"cnesLegalNatureCode","name":"cnesLegalNatureName","label":"Natureza jurídica detalhada · CNES","response":"cnesLegalNatures","source":"competence"},
    {"key":"cnesHospitalSUS","payload":"cnesHospitalSUSCode","name":"cnesHospitalSUSName","label":"Atendimento hospitalar SUS · CNES atual","response":"cnesHospitalSUS","source":"current"},
)
CNES_OPEN_DATA_HOST = "apidadosabertos.saude.gov.br"
CNES_ESTABLISHMENT_CACHE = UPLOADS/".cache"/"cnes-establishment-classifications.sqlite3"
CNES_ESTABLISHMENT_CACHE_LOCK = threading.RLock()
FILENAME = re.compile(r"^(?P<kind>[A-Z]{2,4}?)(?P<uf>[A-Z]{2})(?P<yy>\d{2})(?P<mm>\d{2})(?:[A-Z])?\.DBC$", re.I)
ANNUAL_FILENAME_PATTERNS = {
    "SINAN": re.compile(r"^(?P<kind>[A-Z0-9]{2,8}?)BR(?P<yy>\d{2})\.DBC$", re.I),
    "SIM": re.compile(r"^DO(?P<uf>[A-Z]{2})(?P<year>19\d{2}|20\d{2})\.DBC$", re.I),
    "SINASC": re.compile(r"^DN(?P<uf>[A-Z]{2})(?P<year>19\d{2}|20\d{2})\.DBC$", re.I),
}
SP_EXTRA_DIMENSIONS = (("SP_NAIH","AIH"),("SP_PF_DOC","CNS do profissional"))
JOB_WRITE_LOCK = threading.Lock()
ATOMIC_JOB_WRITE_LOCK = threading.RLock()
SLOW_FALLBACK_LIMIT = 8 * 1024 * 1024
# Bases DBC estaduais podem levar vários minutos para decodificar. O limite
# anterior de dois minutos encerrava conversões válidas no Windows.
NATIVE_TIMEOUT_SECONDS = 3600
ALLOW_FTP_FALLBACK = os.environ.get("TABWIN2_ALLOW_FTP_FALLBACK", "1").strip().lower() not in {"0", "false", "no", "off"}
try:
    MAX_HEAVY_JOBS = max(1, min(int(os.environ.get("TABWIN2_MAX_HEAVY_JOBS", "2")), 8))
except ValueError:
    MAX_HEAVY_JOBS = 2

def dbf_reader():
    import sys
    sys.path.insert(0, str(VENDOR))
    from dbfread import DBF
    return DBF

def safe_upload_relative(relative: str, suffix: str) -> tuple[Path, str]:
    if not isinstance(relative, str) or not relative or len(relative) > 600 or "\x00" in relative:
        raise ValueError("Arquivo inválido.")
    normalized=relative.replace("\\", "/")
    posix=PurePosixPath(normalized); windows=PureWindowsPath(relative)
    parts=normalized.split("/")
    if posix.is_absolute() or windows.is_absolute() or windows.drive or any(part in {"", ".", ".."} or ":" in part for part in parts):
        raise ValueError("O caminho do arquivo é inválido.")
    path=(UPLOADS.joinpath(*parts)).resolve()
    if not path.is_relative_to(UPLOADS) or path.suffix.lower()!=suffix.lower() or not path.is_file():
        raise ValueError("O arquivo não existe na biblioteca ou o caminho é inválido.")
    return path,path.relative_to(UPLOADS).as_posix()

def safe_file(relative: str) -> Path:
    path,_=safe_upload_relative(relative,".dbc")
    return path

def safe_converted_path(source_relative: str, create_parent: bool = False) -> Path:
    relative=converted_relative(source_relative)
    target=UPLOADS/relative
    parent=target.parent.resolve()
    if not parent.is_relative_to(UPLOADS):
        raise ValueError("O destino convertido está fora da biblioteca.")
    if create_parent:
        parent.mkdir(parents=True,exist_ok=True)
        parent=target.parent.resolve()
        if not parent.is_relative_to(UPLOADS): raise ValueError("O destino convertido está fora da biblioteca.")
    return parent/target.name

def safe_dbf(relative: str, source_relative: str) -> Path:
    path,canonical=safe_upload_relative(relative,".dbf")
    expected=safe_converted_path(source_relative)
    if "CONVERTIDOS" not in path.relative_to(UPLOADS).parts or os.path.normcase(str(path))!=os.path.normcase(str(expected)):
        raise ValueError("O DBF convertido não corresponde ao DBC selecionado.")
    if canonical != path.relative_to(UPLOADS).as_posix():
        raise ValueError("O caminho do DBF convertido é inválido.")
    return path

def dbf_layout(path: Path):
    with path.open("rb") as stream:
        header=stream.read(32)
        if len(header)<32: raise ValueError("Cabeçalho DBF incompleto.")
        count=int.from_bytes(header[4:8],"little")
        header_len=int.from_bytes(header[8:10],"little")
        record_len=int.from_bytes(header[10:12],"little")
        if header_len<33 or record_len<2: raise ValueError("Estrutura DBF inválida.")
        stream.seek(0); raw=stream.read(header_len)
    fields={}; offset=1; pos=32
    while pos+32<=len(raw) and raw[pos]!=0x0D:
        desc=raw[pos:pos+32]
        name=desc[:11].split(b"\0",1)[0].decode("ascii","replace").strip().upper()
        length=desc[16]
        if not name or length<1: break
        fields[name]={"offset":offset,"length":length,"type":chr(desc[11]),"decimals":desc[17]}
        offset+=length; pos+=32
    if not fields or offset>record_len: raise ValueError("Campos DBF incompatíveis com o tamanho dos registros.")
    if header_len+count*record_len>path.stat().st_size: raise ValueError("O DBF está incompleto.")
    return count,header_len,record_len,fields

def iter_dbf_fields(path: Path, names: list[str], with_index: bool=False, pre_filter: tuple[str,str | list[str]] | list[tuple[str,str | list[str]]] | None=None, processed_counter: list[int] | None=None, scan_callback=None, as_bytes: bool=False):
    count,header_len,record_len,fields=dbf_layout(path)
    ordered=list(dict.fromkeys(name.upper() for name in names))
    missing=[name for name in ordered if name not in fields]
    if missing: raise ValueError("Campo não encontrado no DBF: "+", ".join(missing))
    slices=[(fields[name]["offset"],fields[name]["length"]) for name in ordered]
    filter_slices=[]
    if pre_filter:
        requested_filters=pre_filter if isinstance(pre_filter,list) else [pre_filter]
        for filter_name,raw_filter_values in requested_filters:
            if not filter_name or not raw_filter_values: continue
            if filter_name.upper() not in fields: raise ValueError("Campo de filtro não encontrado no DBF.")
            filter_values=raw_filter_values if isinstance(raw_filter_values,(list,tuple,set)) else [raw_filter_values]
            expected={str(value).encode("ascii").lstrip(b"0") for value in filter_values if str(value)}
            if expected: filter_slices.append(((fields[filter_name.upper()]["offset"],fields[filter_name.upper()]["length"]),expected))
    with path.open("rb") as stream:
        mapped=mmap.mmap(stream.fileno(),0,access=mmap.ACCESS_READ)
        try:
            next_report=50000
            for index in range(count):
                start=header_len+index*record_len
                if mapped[start]==0x2A: continue
                if processed_counter is not None:
                    processed_counter[0]+=1
                    if scan_callback is not None and processed_counter[0]>=next_report:
                        scan_callback(processed_counter[0],count)
                        next_report+=50000
                if filter_slices and any(mapped[start+offset:start+offset+length].strip(b" \x00").lstrip(b"0") not in expected for (offset,length),expected in filter_slices): continue
                if as_bytes:
                    # Bytes crus do campo (sem decodificar nem aparar): quem chama converte cada valor distinto uma vez só.
                    record=mapped[start:start+record_len]
                    values=tuple(record[offset:offset+length] for offset,length in slices)
                else:
                    values=tuple(mapped[start+offset:start+offset+length].decode("latin1").strip() for offset,length in slices)
                yield (index,values) if with_index else values
        finally:
            mapped.close()

def cache_target(namespace: str, identity: dict[str,Any]):
    digest=hashlib.sha256(json.dumps(identity,sort_keys=True,ensure_ascii=True,separators=(",",":")).encode("utf-8")).hexdigest()
    folder=UPLOADS/".cache"/namespace
    folder.mkdir(parents=True,exist_ok=True)
    return folder/(digest+".json")

def cache_read(target: Path):
    try: return json.loads(target.read_text(encoding="utf-8"))
    except (OSError,ValueError,TypeError): return None

def cache_write(target: Path, value: dict[str,Any], max_bytes: int|None=None, keep: int=50):
    raw=json.dumps(value,ensure_ascii=True,separators=(",",":"))
    if max_bytes is not None and len(raw.encode("utf-8"))>max_bytes: return
    fd,tmp=tempfile.mkstemp(prefix="cache-",suffix=".part",dir=str(target.parent))
    try:
        with os.fdopen(fd,"w",encoding="utf-8") as stream: stream.write(raw)
        Path(tmp).replace(target)
    finally: Path(tmp).unlink(missing_ok=True)
    cached=sorted(target.parent.glob("*.json"),key=lambda p:p.stat().st_mtime,reverse=True)
    for old in cached[keep:]: old.unlink(missing_ok=True)

def cache_file_identity(path: Path):
    stat=path.stat()
    return {"path":path.relative_to(UPLOADS).as_posix(),"size":stat.st_size,"mtime":stat.st_mtime_ns}

def scaled_integer(value: str, decimals: int) -> int:
    value=value.strip()
    if not value: return 0
    try:
        if "e" in value.lower(): return int(Decimal(value)*Decimal(10**decimals))
        negative=value.startswith("-")
        unsigned=value[1:] if value[:1] in {"-","+"} else value
        whole,sep,fraction=unsigned.partition(".")
        digits=(whole or "0")+(fraction[:decimals].ljust(decimals,"0") if decimals else "")
        result=int(digits or "0")
        return -result if negative else result
    except (ValueError,InvalidOperation): return 0

def scaled_text(value: int, decimals: int) -> str:
    return str(value) if decimals==0 else format(Decimal(value).scaleb(-decimals),"f")

def decompress(path: Path, progress=None, expected_size=0, output_path: Path | None = None, method_callback=None):
    exe = VENDOR / "dbc_reader" / "bin" / ("blast-dbf.exe" if os.name == "nt" else "blast-dbf-linux")
    if not exe.exists(): raise RuntimeError("O descompactador DBC não está disponível.")
    if output_path is None:
        fd, tmp = tempfile.mkstemp(suffix=".dbf", prefix="tabwin2-"); os.close(fd)
    else:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = str(output_path)
        Path(tmp).unlink(missing_ok=True)
    stop=threading.Event()
    def watch():
        while not stop.wait(.35):
            try:
                size=Path(tmp).stat().st_size
                pct=min(94,max(3,int(size*90/max(1,expected_size))))
                if progress: progress(pct,size)
            except OSError: pass
    monitor=threading.Thread(target=watch,daemon=True); monitor.start()
    try:
        if method_callback: method_callback("rápido", "Usando o conversor rápido incluído no aplicativo.")
        native_error = None
        try:
            # blast-dbf seeks within the DBC header, so it must open the source
            # by filename. Feeding it through stdin makes it fail and triggers
            # the much slower pure-Python fallback.
            creationflags = 0
            if os.name == "nt":
                creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
            proc = subprocess.run([str(exe), str(path), tmp], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, timeout=NATIVE_TIMEOUT_SECONDS, creationflags=creationflags)
            output_size = Path(tmp).stat().st_size if Path(tmp).exists() else 0
            if proc.returncode or output_size < 32:
                detail = proc.stderr.decode("latin1", "replace").strip()[:300]
                exit_code = proc.returncode & 0xFFFFFFFF
                if exit_code == 0xC000013A:
                    native_error = "o Windows interrompeu o conversor (CTRL+C)"
                else:
                    native_error = detail or f"o conversor rápido encerrou com o código {proc.returncode}"
        except subprocess.TimeoutExpired:
            native_error = f"o conversor rápido excedeu o limite de {NATIVE_TIMEOUT_SECONDS} segundos"
        except OSError as exc:
            native_error = str(exc)

        if native_error:
            if path.stat().st_size > SLOW_FALLBACK_LIMIT:
                raise RuntimeError(
                    "O conversor rápido não conseguiu abrir este arquivo. "
                    "Para evitar uma espera de vários minutos, o modo lento não foi iniciado. "
                    f"Detalhe: {native_error}"
                )
            if method_callback: method_callback("compatibilidade", "Usando o modo de compatibilidade para um arquivo pequeno.")
            import sys
            sys.path.insert(0, str(VENDOR))
            from dbctodbf import DBCDecompress
            DBCDecompress().decompressFile(str(path), tmp)
        if Path(tmp).stat().st_size < 32:
            raise RuntimeError("O arquivo não produziu um DBF válido ao descompactar.")
        stop.set(); monitor.join(timeout=1)
        if progress: progress(96,Path(tmp).stat().st_size)
        return tmp
    except Exception:
        stop.set(); monitor.join(timeout=1)
        Path(tmp).unlink(missing_ok=True); raise

def open_dbf(path: Path):
    tmp = decompress(path)
    try:
        DBF = dbf_reader()
        table = DBF(tmp, load=False, encoding="latin1", char_decode_errors="replace", ignore_missing_memofile=True)
        fields = [{"name":f.name, "type":f.type, "length":f.length, "decimals":f.decimal_count} for f in table.fields]
        return tmp, table, fields
    except Exception:
        Path(tmp).unlink(missing_ok=True); raise

def dbc_header(path: Path):
    # O cabeçalho DBF (incluindo os campos) é preservado sem compressão no DBC.
    with path.open("rb") as stream:
        head=stream.read(32)
        if len(head)<32: raise ValueError("Cabeçalho DBC incompleto.")
        records=int.from_bytes(head[4:8],"little")
        header_len=int.from_bytes(head[8:10],"little")
        if header_len<33 or header_len>65535: raise ValueError("Cabeçalho DBF inválido dentro do DBC.")
        stream.seek(0); raw=stream.read(header_len)
    fields=[]; offset=32
    while offset+32<=len(raw) and raw[offset]!=0x0D:
        desc=raw[offset:offset+32]
        name=desc[:11].split(b"\0",1)[0].decode("ascii","replace").strip()
        if not name: break
        fields.append({"name":name,"type":chr(desc[11]),"length":desc[16],"decimals":desc[17]})
        offset+=32
    if not fields: raise ValueError("O DBC não contém descritores de campos DBF válidos.")
    return fields,records

class FileMetaMatch:
    """Small compatibility wrapper for monthly and annual DATASUS filenames."""
    def __init__(self, values): self.values=values
    def group(self, name): return self.values.get(name)

def meta(path: Path):
    rel = path.relative_to(UPLOADS)
    system = rel.parts[0].upper()
    if system in {"SIA","SIH","CNES"}:
        match = FILENAME.match(path.name)
        if not match: raise ValueError("Nome de arquivo DBC fora do padrão esperado.")
        values=match.groupdict()
        values["year"]=str(2000+int(values["yy"]))
        values["month"]=str(int(values["mm"]))
        return system, values["kind"].upper(), FileMetaMatch(values)
    pattern=ANNUAL_FILENAME_PATTERNS.get(system)
    match=pattern.match(path.name) if pattern else None
    if not match: raise ValueError("Nome de arquivo DBC fora do padrão esperado.")
    values=match.groupdict()
    values.setdefault("kind", "DO" if system=="SIM" else "DN" if system=="SINASC" else "")
    if values.get("year"):
        values["yy"]=str(int(values["year"])%100).zfill(2)
        values["year"]=str(int(values["year"]))
    else:
        values["uf"]="BR"
        values["year"]=str(2000+int(values["yy"]))
    values["mm"]=None
    return system, values["kind"].upper(), FileMetaMatch(values)

def municipality_field(system: str, fieldnames):
    """Return the known service-location field only when this report has it."""
    available={str(name).upper() for name in fieldnames}
    candidates={"SIA":("PA_UFMUN",),"SIH":("MUNIC_MOV",),"SINAN":("ID_MUNICIP","ID_MN_RESI"),"SIM":("CODMUNRES","CODMUNOCOR"),"SINASC":("CODMUNRES","CODMUNNASC"),"CNES":("CO_MUNICIPIO_GESTOR","CO_MUNICIPIO",)}.get(system,())
    return next((name for name in candidates if name in available),"")

def municipality_code(payload, fieldnames, field):
    code=str(payload.get("municipalityCode") or "").strip()
    # Some report layouts do not carry a municipal field. In that case, do not
    # apply a different field with another meaning or block the tabulation.
    if not code or not field or field.upper() not in {str(name).upper() for name in fieldnames}: return ""
    if not re.fullmatch(r"\d{6}",code): raise ValueError("O código do município deve ter seis dígitos.")
    return code

def catalog():
    files=[]; manifest={}; active_jobs={}; definition_identities={}
    for system in ("SIA","SIH"):
        archive=UPLOADS/"DEFINICOES"/"originais"/f"TAB_{system}.zip"
        try:
            if archive.is_file(): definition_identities[system]=cache_file_identity(archive)
        except OSError: pass
    try:
        items=json.loads((UPLOADS/"manifest.json").read_text(encoding="utf-8"))
        if isinstance(items,list): manifest={x.get("path"):x for x in items if isinstance(x,dict)}
    except Exception: pass
    jobs=UPLOADS/".jobs"
    if jobs.is_dir():
        for statefile in sorted(jobs.glob("*.json"),key=lambda p:p.stat().st_mtime,reverse=True):
            try:
                state=read_job_state(statefile)
                source=state.get("source_path")
                if source and source not in active_jobs and state.get("status") in {"queued","running"} and job_worker_alive(state,statefile):
                    active_jobs[source]={"id":state.get("id"),"status":state.get("status"),"progress":state.get("progress",1),"stage":state.get("stage","Leitura em andamento"),"bytes_written":state.get("bytes_written",0),"temporary_path":state.get("temporary_path"),"converter":state.get("converter")}
            except Exception: pass
    for p in UPLOADS.glob("**/*.dbc"):
        try:
            sysname,kind,m=meta(p); rel=p.relative_to(UPLOADS).as_posix(); info=manifest.get(rel,{})
            converted=converted_relative(rel)
            dbf=safe_converted_path(rel)
            dbf_exists=dbf.is_file(); dbf_stat=dbf.stat() if dbf_exists else None
            source_stat=p.stat()
            file_year=int(m.group("year")); file_month=int(m.group("month")) if m.group("month") else None
            files.append({"path":rel,"name":p.name,"system":sysname,"kind":kind,"uf":m.group("uf").upper(),"year":file_year,"month":file_month,"size":source_stat.st_size,"mtime_ns":source_stat.st_mtime_ns,"downloaded_at":info.get("downloaded_at"),"converted":dbf_exists,"dbf_path":converted if dbf_exists else None,"dbf_size":dbf_stat.st_size if dbf_stat else None,"dbf_mtime_ns":dbf_stat.st_mtime_ns if dbf_stat else None,"conversion":active_jobs.get(rel)})
        except Exception: continue
    files.sort(key=lambda x:(x["system"],-x["year"],-(x["month"] or 0),x["name"]))
    return {"ok":True,"files":files,"library_root":str(UPLOADS),"definitionIdentities":definition_identities}

def delete_library_file(payload: dict[str,Any]):
    source=safe_file(payload.get("path",""))
    relative=source.relative_to(UPLOADS).as_posix()
    with source_use_locks([relative],blocking=False):
        return _delete_library_file_locked(payload,source,relative)

def _delete_library_file_locked(payload: dict[str,Any], source: Path, relative: str):
    system,_,_=meta(source)
    if system not in {"SIA","SIH","SINAN","SIM","SINASC","CNES"}:
        raise ValueError("Este tipo de arquivo não pode ser removido pela biblioteca.")

    jobs=UPLOADS/".jobs"
    if jobs.is_dir():
        for statefile in jobs.glob("*.json"):
            try:
                state=read_job_state(statefile)
            except Exception:
                pass
            else:
                if state.get("source_path")==relative and state.get("status") in {"queued","running"} and job_worker_alive(state,statefile):
                    raise ValueError("Este arquivo está sendo preparado para leitura. Aguarde a conclusão antes de removê-lo.")
        tabulation_jobs=jobs/"tabulations"
        if tabulation_jobs.is_dir():
            for statefile in tabulation_jobs.glob("*.json"):
                try:
                    state=read_job_state(statefile)
                except Exception:
                    pass
                else:
                    if state.get("status") not in {"queued","running"}:
                        continue
                    selected={str(value).replace("\\","/") for value in state.get("active_sources",[])}
                    data=state.get("payload") or {}
                    selected.add(str(data.get("path") or "").replace("\\","/"))
                    selected.update(str(item.get("path") or "").replace("\\","/") for item in data.get("sources",[]) if isinstance(item,dict))
                    if relative in selected and job_worker_alive(state,statefile):
                        raise ValueError("Este arquivo está sendo usado por uma tabulação em andamento. Aguarde a conclusão antes de removê-lo.")

    converted=safe_converted_path(relative)
    source.unlink()
    converted.unlink(missing_ok=True)
    for partial in converted.parent.glob(converted.name+".*.part"):
        try:
            partial.unlink(missing_ok=True)
        except OSError:
            pass

    remove_manifest_entry(relative)

    # The client already has the current library list and removes this item locally.
    # Rebuilding the catalog here recursively walks every DBC and stats every DBF,
    # making a simple file deletion wait on unrelated bases.
    return {"ok":True,"deleted":{"path":relative,"name":source.name}}

def remove_manifest_entry(relative: str):
    manifest=UPLOADS/"manifest.json"
    try:
        with interprocess_lock(UPLOADS/".jobs"/"storage.lock"):
            items=json.loads(manifest.read_text(encoding="utf-8"))
            if not isinstance(items,list): return
            retained=[item for item in items if not isinstance(item,dict) or str(item.get("path") or "").replace("\\","/")!=relative]
            if len(retained)==len(items): return
            fd,temporary=tempfile.mkstemp(prefix=f"manifest-{os.getpid()}-",suffix=".json.part",dir=str(UPLOADS))
            try:
                with os.fdopen(fd,"w",encoding="utf-8") as stream:
                    stream.write(json.dumps(retained,ensure_ascii=False,indent=2)+"\n")
                os.replace(temporary,manifest)
            finally:
                Path(temporary).unlink(missing_ok=True)
    except (OSError,json.JSONDecodeError):
        pass

def converted_relative(source_relative: str) -> str:
    source=safe_file(source_relative)
    rel=source.relative_to(UPLOADS)
    return (Path("CONVERTIDOS")/rel.parent/(rel.stem+".dbf")).as_posix()

def jobfile(job_id: str) -> Path:
    if not re.fullmatch(r"[a-f0-9]{32}",str(job_id)): raise ValueError("Identificador de conversão inválido.")
    folder=UPLOADS/".jobs"; folder.mkdir(parents=True,exist_ok=True)
    return folder/(job_id+".json")

@contextmanager
def _job_directory_lock(folder: Path):
    """Serialize job status replacements across the web process and workers."""
    lock_path=folder/".job-write.lock"
    with interprocess_lock(lock_path):
        yield

@contextmanager
def source_use_locks(relative_paths, blocking=True):
    """Cross-process locks shared by readers/converters and library deletion."""
    lock_folder=UPLOADS/".jobs"/"file-locks"
    lock_folder.mkdir(parents=True,exist_ok=True)
    try:
        identities=sorted({str(path).replace("\\","/").casefold() for path in relative_paths})
        with ExitStack() as stack:
            for identity in identities:
                lock_path=lock_folder/(hashlib.sha256(identity.encode("utf-8")).hexdigest()+".lock")
                stack.enter_context(interprocess_lock(lock_path,blocking=blocking))
            yield
    except TimeoutError as exc:
        if not blocking:
            raise ValueError("Este arquivo está em uso por uma conversão, tabulação ou exportação. Aguarde e tente novamente.") from exc
        raise
    except (OSError,BlockingIOError) as exc:
        if not blocking:
            raise ValueError("Este arquivo está em uso por uma conversão, tabulação ou exportação. Aguarde e tente novamente.") from exc
        raise

def job_worker_alive(state: dict[str,Any], statefile: Path) -> bool:
    pid=state.get("worker_pid")
    if isinstance(pid,int) and pid>0:
        if os.name=='nt':
            # os.kill(pid, 0) terminates a process on Windows; query its state instead.
            import ctypes
            from ctypes import wintypes
            kernel=ctypes.WinDLL('kernel32',use_last_error=True)
            kernel.OpenProcess.argtypes=[wintypes.DWORD,wintypes.BOOL,wintypes.DWORD]
            kernel.OpenProcess.restype=wintypes.HANDLE
            kernel.GetExitCodeProcess.argtypes=[wintypes.HANDLE,ctypes.POINTER(wintypes.DWORD)]
            kernel.GetExitCodeProcess.restype=wintypes.BOOL
            kernel.CloseHandle.argtypes=[wintypes.HANDLE]
            handle=kernel.OpenProcess(0x1000,False,pid)
            if not handle: return ctypes.get_last_error()==5
            try:
                code=wintypes.DWORD()
                return bool(kernel.GetExitCodeProcess(handle,ctypes.byref(code))) and code.value==259
            finally:
                kernel.CloseHandle(handle)
        try:
            os.kill(pid,0)
            return True
        except PermissionError:
            return True
        except OSError:
            return False
    try: return time.time()-statefile.stat().st_mtime<300
    except OSError: return False

def job_status_grace_elapsed(statefile: Path, seconds: float = 15) -> bool:
    """Avoid reporting a worker as interrupted during its final atomic write."""
    try: return time.time()-statefile.stat().st_mtime>=seconds
    except OSError: return True

@contextmanager
def reserve_heavy_job_slot():
    with interprocess_lock(UPLOADS/".jobs"/"heavy-jobs.lock"):
        active=0
        root=UPLOADS/".jobs"
        for folder in (root,root/"tabulations"):
            if not folder.is_dir(): continue
            for statefile in folder.glob("*.json"):
                if statefile.name.endswith(".result.json"): continue
                try:
                    state=read_job_state(statefile)
                    if state.get("status") in {"queued","running"} and job_worker_alive(state,statefile):
                        active+=1
                except (OSError,ValueError,TypeError):
                    continue
        if active>=MAX_HEAVY_JOBS:
            raise ValueError(f"Há {active} processos pesados em andamento. Aguarde uma vaga antes de iniciar outra conversão ou tabulação.")
        yield

def atomic_job_write(target: Path, data: dict[str,Any]):
    target.parent.mkdir(parents=True,exist_ok=True)
    with ATOMIC_JOB_WRITE_LOCK, _job_directory_lock(target.parent):
        descriptor,temp_name=tempfile.mkstemp(prefix=f".{target.stem}.{os.getpid()}.{threading.get_ident()}.",suffix=".part",dir=str(target.parent))
        temporary=Path(temp_name)
        try:
            with os.fdopen(descriptor,"w",encoding="utf-8") as stream:
                stream.write(json.dumps(data,ensure_ascii=True))
                stream.flush()
            for attempt in range(80):
                try:
                    os.replace(temporary,target)
                    return
                except PermissionError:
                    if os.name=="nt" and attempt==0 and target.exists():
                        try: os.chmod(target,target.stat().st_mode|stat.S_IWRITE)
                        except OSError: pass
                    if attempt==79: raise
                    time.sleep(min(.12,.025*(attempt+1)))
        finally:
            temporary.unlink(missing_ok=True)

def read_job_state(target: Path) -> dict[str,Any]:
    """Read a job snapshot without racing its atomic replacement on Windows."""
    with ATOMIC_JOB_WRITE_LOCK, _job_directory_lock(target.parent):
        for attempt in range(6):
            try:
                return json.loads(target.read_text(encoding="utf-8"))
            except PermissionError:
                if attempt == 5: raise
                time.sleep(.04 * (attempt + 1))

def write_job(job_id: str, data: dict[str,Any]):
    target=jobfile(job_id)
    with JOB_WRITE_LOCK:
        atomic_job_write(target,data)

def start_conversion(source_relative: str):
    source=safe_file(source_relative); canonical=source.relative_to(UPLOADS).as_posix()
    with source_use_locks([canonical]):
        return _start_conversion_locked(canonical)

def _start_conversion_locked(source_relative: str):
    source=safe_file(source_relative); source_relative=source.relative_to(UPLOADS).as_posix(); system,kind,_=meta(source); fields,records=dbc_header(source)
    expected=32+32*len(fields)+1+records*(1+sum(f["length"] for f in fields))+1
    target=safe_converted_path(source_relative,create_parent=True)
    if target.is_file() and target.stat().st_size==expected:
        return {"ok":True,"done":True,"progress":100,"dbf_path":target.relative_to(UPLOADS).as_posix(),"dbfIdentity":cache_file_identity(target),"message":"A leitura desta base já está preparada."}
    jobs=UPLOADS/".jobs"
    if jobs.exists():
        for statefile in jobs.glob("*.json"):
            try:
                active=read_job_state(statefile)
                if active.get("source_path")==source_relative and active.get("status") in {"queued","running"}:
                    if job_worker_alive(active,statefile):
                        return {"ok":True,"done":False,"job_id":active["id"],"progress":active.get("progress",1),"stage":active.get("stage","Conversão em andamento")}
                    active.update(status="error",stage="Leitura interrompida",message="A leitura anterior parou de atualizar. Inicie novamente para continuar.")
                    write_job(active["id"],active)
            except Exception: pass
    with reserve_heavy_job_slot():
        job_id=secrets.token_hex(16)
        dbf_relative=converted_relative(source_relative)
        temporary_relative=dbf_relative+f".{job_id}.part"
        write_job(job_id,{"id":job_id,"status":"queued","progress":1,"stage":"Preparando a leitura","message":"A base entrou na fila de leitura.","source_path":source_relative,"expected_size":expected,"dbf_path":dbf_relative,"temporary_path":temporary_relative})
        command=[sys.executable,str(Path(__file__).resolve()),"--worker",job_id]
        flags=getattr(subprocess,"DETACHED_PROCESS",0x00000008)|getattr(subprocess,"CREATE_NEW_PROCESS_GROUP",0x00000200) if os.name=="nt" else 0
        try:
            subprocess.Popen(command,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,creationflags=flags,start_new_session=os.name!="nt",cwd=str(ROOT))
        except Exception as exc:
            failed=read_job_state(jobfile(job_id)); failed.update(status="error",stage="Não foi possível iniciar",message="A preparação não iniciou. Tente novamente.")
            write_job(job_id,failed)
            raise RuntimeError("Não foi possível iniciar a preparação do arquivo.") from exc
    return {"ok":True,"done":False,"job_id":job_id,"progress":1,"stage":"Preparando a leitura"}

def conversion_status(job_id: str):
    path=jobfile(job_id)
    if not path.is_file(): raise ValueError("Conversão não encontrada.")
    state=read_job_state(path)
    if state.get("status") in {"queued","running"} and not job_worker_alive(state,path) and job_status_grace_elapsed(path):
        state.update(status="error",stage="Leitura interrompida",message="A preparação da leitura parou de atualizar. Tente iniciar novamente.")
        write_job(job_id,state)
    return {"ok":True,**state}

def run_conversion_worker(job_id: str):
    state=read_job_state(jobfile(job_id)); source=safe_file(state["source_path"]); relative=source.relative_to(UPLOADS).as_posix()
    with source_use_locks([relative]):
        return _run_conversion_worker_locked(job_id)

def _run_conversion_worker_locked(job_id: str):
    state=read_job_state(jobfile(job_id)); source_rel=state["source_path"]
    source=safe_file(source_rel); source_rel=source.relative_to(UPLOADS).as_posix(); target=safe_converted_path(source_rel,create_parent=True)
    temporary_output=target.with_name(target.name+f".{job_id}.part")
    try:
        state.update(status="running",stage="Preparando a leitura do DBC",progress=2,message="A leitura da base está em andamento.",worker_pid=os.getpid()); write_job(job_id,state)
        def progress(pct,size):
            state.update(progress=pct,bytes_written=size,stage="Lendo dados da base",status="running"); write_job(job_id,state)
        def method_changed(method,message):
            state.update(converter=method,message=message); write_job(job_id,state)
        dbc_header_info,records=dbc_header(source)
        expected=32+32*len(dbc_header_info)+1+records*(1+sum(f["length"] for f in dbc_header_info))+1
        decompressed=decompress(source,progress,expected,temporary_output,method_changed)
        state.update(stage="Finalizando a leitura",progress=98); write_job(job_id,state)
        os.replace(decompressed,target)
        state.update(status="done",stage="Leitura preparada",progress=100,dbf_path=target.relative_to(UPLOADS).as_posix(),dbfIdentity=cache_file_identity(target),bytes_written=target.stat().st_size,message="A base está pronta para tabulação."); write_job(job_id,state)
    except Exception as exc:
        temporary_output.unlink(missing_ok=True)
        state.update(status="error",stage="Não foi possível preparar a leitura",message=str(exc)); write_job(job_id,state)

def tabulation_jobfile(job_id: str) -> Path:
    if not re.fullmatch(r"[a-f0-9]{32}",str(job_id)): raise ValueError("Identificador de tabulação inválido.")
    folder=UPLOADS/".jobs"/"tabulations"; folder.mkdir(parents=True,exist_ok=True)
    return folder/(job_id+".json")

def write_tabulation_job(job_id: str, state: dict[str,Any]):
    target=tabulation_jobfile(job_id)
    with JOB_WRITE_LOCK:
        atomic_job_write(target,state)

def start_report_download(payload: dict[str,Any]):
    from datasus import VALID_UFS
    system=payload.get('system')
    year=payload.get('year'); month=payload.get('month')
    uf=str(payload.get('uf') or '').upper()
    names=payload.get('names')
    if system not in {'sia','sih'} or type(year) is not int or not 2008<=year<=date.today().year or type(month) is not int or not 1<=month<=12 or uf not in VALID_UFS:
        raise ValueError('Base, local ou competência inválida para download.')
    if not isinstance(names,list) or len(names)!=1 or not isinstance(names[0],str) or not re.fullmatch(r'[A-Za-z0-9]{2,8}[A-Za-z]{2}\d{4}[A-Za-z]?\.dbc',names[0],re.I):
        raise ValueError('Selecione um arquivo DBC por transferência.')
    request={'action':'report_download_worker','system':system,'year':year,'month':month,'uf':uf,'names':[names[0].upper()]}
    key=hashlib.sha256(json.dumps(request,sort_keys=True).encode()).hexdigest()
    with interprocess_lock(UPLOADS/'.jobs'/'file-locks'/f'download-start-{key}.lock'):
        return _start_tabulation_locked(request,[])

def start_tabulation(payload: dict[str,Any]):
    payload=json.loads(json.dumps(payload))
    if payload.get("predefinedReport")==CNES_SMALL_PHILANTHROPIC_HOSPITALS_REPORT_ID:
        year=payload.get("year"); month=payload.get("month")
        if not isinstance(year,int) or not 2005<=year<=date.today().year or not isinstance(month,int) or not 1<=month<=12:
            raise ValueError("Selecione uma competência válida do CNES, a partir de 2005.")
        if not _cnes_small_hpp_has_fast_result(year,month) and month not in _cnes_st_national_competencies(year):
            raise ValueError(f"A competência {month:02d}/{year} ainda não está publicada para todas as unidades da Federação no CNES.")
        return _start_tabulation_locked(payload,[])
    if payload.get("predefinedReport") in {"sinan-dengue","sinan-chikungunya","sinan-zika",SINAN_WORKHEALTH_REPORT_ID,"sim-mortalidade","sim-mortalidade-infantil","srag-semanal","sinasc-maternidades","sisagua-residual-desinfetante","pqavs-obitos-arboviroses","pqavs-contatos-hanseniase","pqavs-contatos-tuberculose","pqavs-sifilis-congenita","pqavs-violencia-raca-cor","chagas-aguda-cronica","sim-mortalidade-materna-fetal","pqavs-cobertura-vacinal","pqavs-aplicacoes-estabelecimento","cnes-salas-imunizacao"}:
        year=payload.get("year")
        month=payload.get("month")
        uf=str(payload.get("uf") or "").upper()
        municipality=str(payload.get("municipalityCode") or "")
        minimum_year=2005 if payload.get("predefinedReport")=="cnes-salas-imunizacao" else 2007 if payload.get("predefinedReport")==SINAN_WORKHEALTH_REPORT_ID else 2000
        if not isinstance(year,int) or year<minimum_year or year>date.today().year:
            raise ValueError(f"Selecione um ano entre {minimum_year} e o ano atual.")
        if not isinstance(month,int) or month<1 or month>12:
            raise ValueError("Selecione uma competência válida.")
        if uf not in PREDEFINED_UF_CODES or not re.fullmatch(r"\d{6}",municipality) or municipality[:2]!=PREDEFINED_UF_CODES[uf]:
            raise ValueError("Selecione um município válido da unidade da Federação escolhida.")
        if payload.get("predefinedReport")=="sinasc-maternidades":
            if year<2010 or payload.get("view") not in {"full","detail"}:
                raise ValueError("Selecione um ano e uma visão válidos para o SINASC.")
            if payload["view"]=="detail" and not re.fullmatch(r"\d{7}",str(payload.get("establishmentCode") or "")):
                raise ValueError("Selecione um estabelecimento válido para detalhar.")
        return _start_tabulation_locked(payload,[])
    raw_sources=payload.get("sources")
    has_multiple=isinstance(raw_sources,list) and len(raw_sources)>0
    entries=raw_sources if has_multiple else [{"path":payload.get("path",""),"dbfPath":payload.get("dbfPath")}]
    if not isinstance(entries,list) or not 1<=len(entries)<=50:
        raise ValueError("A lista de arquivos da tabulação é inválida.")
    canonical_sources=[]; normalized_entries=[]
    for entry in entries:
        if not isinstance(entry,dict): raise ValueError("A lista de arquivos da tabulação é inválida.")
        source=safe_file(entry.get("path",""))
        canonical=source.relative_to(UPLOADS).as_posix()
        dbf_path=entry.get("dbfPath")
        if dbf_path:
            safe_dbf(str(dbf_path),canonical)
            dbf_path=converted_relative(canonical)
        normalized_entries.append({**entry,"path":canonical,**({"dbfPath":dbf_path} if dbf_path else {})})
        canonical_sources.append(canonical)
    if has_multiple:
        payload["sources"]=normalized_entries
    else:
        payload["path"]=canonical_sources[0]
        if normalized_entries[0].get("dbfPath"): payload["dbfPath"]=normalized_entries[0]["dbfPath"]
    with source_use_locks(canonical_sources):
        return _start_tabulation_locked(payload,canonical_sources)

def _start_tabulation_locked(payload: dict[str,Any], active_sources: list[str]):
    if len(json.dumps(payload,ensure_ascii=True))>100000: raise ValueError("A configuração da tabulação é grande demais.")
    request_hash=hashlib.sha256(json.dumps(payload,sort_keys=True,ensure_ascii=True,separators=(",",":")).encode("utf-8")).hexdigest()
    folder=UPLOADS/".jobs"/"tabulations"
    folder.mkdir(parents=True,exist_ok=True)
    for existing in folder.glob("*.json"):
        if existing.name.endswith(".result.json"): continue
        try:
            state=read_job_state(existing)
            if state.get("request_hash")!=request_hash or state.get("status") not in {"queued","running"}:
                continue
            if job_worker_alive(state,existing):
                return {"ok":True,"job_id":state["id"],"status":state["status"],"progress":state.get("progress",1),"stage":state.get("stage","Tabulação em andamento"),"reused":True}
        except (OSError,ValueError,TypeError,KeyError):
            continue
    with reserve_heavy_job_slot():
        job_id=secrets.token_hex(16)
        write_tabulation_job(job_id,{"id":job_id,"request_hash":request_hash,"status":"queued","progress":1,"stage":"Preparando tabulação","payload":payload,"active_sources":active_sources})
        command=[sys.executable,str(Path(__file__).resolve()),"--tabulate-worker",job_id]
        flags=getattr(subprocess,"DETACHED_PROCESS",0x00000008)|getattr(subprocess,"CREATE_NEW_PROCESS_GROUP",0x00000200) if os.name=="nt" else 0
        try:
            subprocess.Popen(command,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,creationflags=flags,start_new_session=os.name!="nt",cwd=str(ROOT))
        except Exception:
            tabulation_jobfile(job_id).unlink(missing_ok=True)
            raise
    return {"ok":True,"job_id":job_id,"status":"queued","progress":1,"stage":"Preparando tabulação"}

def tabulation_status(job_id: str):
    path=tabulation_jobfile(job_id)
    if not path.is_file(): raise ValueError("Tabulação não encontrada.")
    state=read_job_state(path)
    if state.get("status") in {"queued","running"} and not job_worker_alive(state,path) and job_status_grace_elapsed(path):
        state.update(status="error",stage="Tabulação interrompida",message="A leitura parou de atualizar. Inicie a tabulação novamente.")
        state.pop("payload",None)
        write_tabulation_job(job_id,state)
    output={key:state.get(key) for key in ("id","status","progress","stage","message")}
    if state.get("status")=="done":
        result_path=path.with_suffix(".result.json")
        if not result_path.is_file(): raise ValueError("O resultado da tabulação não foi encontrado.")
        output["result"]=json.loads(result_path.read_text(encoding="utf-8"))
    return {"ok":True,**output}

def run_tabulation_worker(job_id: str):
    queued=read_job_state(tabulation_jobfile(job_id))
    sources=queued.get("active_sources") or []
    if not sources:
        data=queued.get("payload") or {}
        sources=[str(data.get("path") or "")]
        sources.extend(str(item.get("path") or "") for item in data.get("sources",[]) if isinstance(item,dict))
    sources=[safe_file(item).relative_to(UPLOADS).as_posix() for item in sources if item]
    with source_use_locks(sources):
        return _run_tabulation_worker_locked(job_id)

def _run_tabulation_worker_locked(job_id: str):
    path=tabulation_jobfile(job_id)
    state=read_job_state(path)
    payload=state.pop("payload")
    state["worker_pid"]=os.getpid()
    state["status"]="running"
    write_tabulation_job(job_id,state)
    try:
        def progress(pct,stage):
            state.update(status="running",progress=pct,stage=stage)
            write_tabulation_job(job_id,state)
        if payload.get('action')=='report_download_worker':
            from datasus import download_selected
            progress(1,'Baixando '+payload['names'][0])
            result={'ok':True,**download_selected(payload['system'],payload['year'],payload['month'],payload['names'],uf=payload['uf'])}
        else:
            result=tabulate(payload,progress)
        result_path=path.with_suffix(".result.json")
        temporary=result_path.with_suffix(".json.part")
        try:
            temporary.write_text(json.dumps(result,ensure_ascii=True,default=str),encoding="utf-8")
            os.replace(temporary,result_path)
        finally:
            temporary.unlink(missing_ok=True)
        state.update(status="done",progress=100,stage="Tabulação concluída",message="Resultado pronto.")
        write_tabulation_job(job_id,state)
    except Exception as exc:
        state.update(status="error",stage="Não foi possível tabular",message=str(exc))
        write_tabulation_job(job_id,state)

def ensure_archive(system: str) -> Path:
    folder=UPLOADS/"DEFINICOES"/"originais"; folder.mkdir(parents=True,exist_ok=True)
    path=folder/f"TAB_{system}.zip"
    with interprocess_lock(folder/f"TAB_{system}.lock"):
        if not path.exists() or not 1000 <= path.stat().st_size <= 512*1024*1024:
            tmp=path.with_suffix(".zip.part")
            remote=f"/dissemin/publicos/{'SIASUS' if system=='SIA' else 'SIHSUS'}/200801_/Auxiliar/TAB_{system}.zip"
            try:
                try:
                    portal_download_file(remote, f"TAB_{system}.zip", tmp)
                except Exception as https_error:
                    if not ALLOW_FTP_FALLBACK:
                        raise RuntimeError(f"Não foi possível baixar as definições oficiais por HTTPS. O fallback FTP está desativado. Detalhe: {https_error}") from https_error
                    try:
                        ftp=FTP("ftp.datasus.gov.br",timeout=12); ftp.login(); ftp.set_pasv(True)
                        try:
                            written=0
                            with tmp.open("wb") as out:
                                def write_chunk(chunk):
                                    nonlocal written
                                    written+=len(chunk)
                                    if written>512*1024*1024: raise RuntimeError("O pacote de definições ultrapassou o limite permitido.")
                                    out.write(chunk)
                                ftp.retrbinary(f"RETR {remote}",write_chunk,blocksize=1024*1024)
                        finally:
                            try: ftp.quit()
                            except Exception: ftp.close()
                    except Exception as ftp_error:
                        raise RuntimeError(f"Não foi possível baixar as definições oficiais por HTTPS nem FTP. HTTPS: {https_error}; FTP: {ftp_error}") from ftp_error
                if not 1000 <= tmp.stat().st_size <= 512*1024*1024: raise RuntimeError("O pacote oficial de definições chegou incompleto ou excedeu o limite permitido.")
                with zipfile.ZipFile(tmp) as archive:
                    if len(archive.infolist())>50000: raise RuntimeError("O pacote de definições contém itens demais.")
                tmp.replace(path)
            finally:
                tmp.unlink(missing_ok=True)
    return path

def archive_def(system: str, kind: str):
    if system.upper() not in {"SIA","SIH"}: return None,None
    name=DEF_MAP.get(kind)
    if not name: return None,None
    archive=ensure_archive(system)
    with zipfile.ZipFile(archive) as z:
        matches=[item for item in z.infolist() if PurePosixPath(item.filename).name.lower()==name.lower()]
        if not matches: return name,None
        if len(matches)!=1 or matches[0].file_size>16*1024*1024: raise RuntimeError("A definição oficial contém um item inválido ou grande demais.")
        data=z.read(matches[0])
    dest=UPLOADS/"DEFINICOES"/system/name
    dest.parent.mkdir(parents=True,exist_ok=True)
    if not dest.exists() or dest.stat().st_size!=len(data): dest.write_bytes(data)
    return name,data

GENERIC_FIELD_LABELS={
    "DT_NOTIFIC":"Data da notificação · DT_NOTIFIC","ID_MUNICIP":"Município de notificação · ID_MUNICIP",
    "ID_MN_RESI":"Município de residência · ID_MN_RESI","CS_SEXO":"Sexo · CS_SEXO","NU_IDADE_N":"Idade · NU_IDADE_N",
    "CS_RACA":"Raça/cor · CS_RACA","ID_OCUPA_N":"Ocupação · CBO · ID_OCUPA_N","DOENCA_TRA":"Exposição decorrente do trabalho · DOENCA_TRA",
    "CODMUNRES":"Município de residência · CODMUNRES","CODMUNOCOR":"Município de ocorrência · CODMUNOCOR",
    "CODMUNNASC":"Município de nascimento · CODMUNNASC","CO_CNES":"Estabelecimento · CNES · CO_CNES",
    "CO_MUNICIPIO":"Município · CO_MUNICIPIO","CO_MUNICIPIO_GESTOR":"Município gestor · CO_MUNICIPIO_GESTOR",
    "PA_UFMUN":"Estabelecimento de atendimento · PA_UFMUN","PA_VALAPR":"Valor aprovado · PA_VALAPR",
    "PA_VALPRO":"Valor apresentado · PA_VALPRO","PA_QTDAPR":"Quantidade aprovada · PA_QTDAPR",
    "PA_QTDPRO":"Quantidade apresentada · PA_QTDPRO","MUNIC_MOV":"Município do atendimento · MUNIC_MOV",
}

def generated_field_label(name: str) -> str:
    code=str(name).upper()
    if code in GENERIC_FIELD_LABELS: return GENERIC_FIELD_LABELS[code]
    readable=re.sub(r"_+"," ",code).strip().title()
    return f"{readable} · {code}" if readable else code

def generated_definition(fields):
    """Build usable line/column/filter options from a DBC header when no DEF ships with the dataset."""
    import csv,io
    output=io.StringIO(newline="")
    writer=csv.writer(output,lineterminator="\n")
    for field in fields:
        name=str(field.get("name") or "").upper()
        if not re.fullmatch(r"[A-Z0-9_]{1,11}",name): continue
        label=generated_field_label(name)
        writer.writerow(["L"+label,name])
        writer.writerow(["C"+label,name])
        writer.writerow(["S"+label,name])
        if str(field.get("type") or "").upper() in {"N","F","I","B"}:
            writer.writerow(["I"+label,name])
    return output.getvalue().encode("cp1252", "replace")

def definition_for(system: str, kind: str, fields):
    name,data=archive_def(system,kind)
    if data is not None: return name,data,"oficial"
    return f"Estrutura do arquivo · {system} {kind}",generated_definition(fields),"cabeçalho DBC"

def parse_def(data: bytes, fields: list[dict[str,Any]]):
    text=data.decode("cp1252","replace")
    names={f["name"].upper() for f in fields}; rows=[]; increments=[]; selections=[]; group=None
    import csv, io
    for line_no,row in enumerate(csv.reader(io.StringIO(text), delimiter=",")):
        if not row: continue
        head=row[0].strip().lstrip("\ufeff")
        if not head or head.startswith((";","?","/")) or head.upper().startswith("ADADOS"): continue
        cmd=head[:1].upper(); label=head[1:].strip().strip('"')
        if len(row)==1 and cmd=="G":
            field=head[1:].strip().strip('"').upper()
            if field in names: group={"id":field,"label":field,"field":field,"command":"G"}
            continue
        if len(row)<2: continue
        field=row[1].strip().strip('"').upper()
        if cmd not in {"L","C","S","D","T","I","G"} or not field or field not in names: continue
        item={"id":f"{cmd}:{line_no}","label":label or field,"field":field,"command":cmd,"descField":row[2].strip().strip('"') if len(row)>2 else "","relation":row[3].strip().strip('"') if len(row)>3 else ""}
        if cmd in {"L","D","T"}: rows.append(item)
        if cmd=="I": increments.append(item)
        if cmd=="S": selections.append(item)
        if cmd=="G": group=item
    # Column definitions are C and T (T also line); increment fields are I.
    cols=[]
    for line_no,row in enumerate(csv.reader(io.StringIO(text), delimiter=",")):
        if row and row[0].strip() and row[0].strip()[:1].upper() in {"C","T"} and len(row)>=2:
            field=row[1].strip().strip('"').upper()
            if field in names: cols.append({"id":f"{row[0].strip()[:1].upper()}:{line_no}","label":row[0].strip()[1:].strip().strip('"') or field,"field":field,"command":row[0].strip()[:1].upper(),"descField":row[2].strip().strip('"') if len(row)>2 else "","relation":row[3].strip().strip('"') if len(row)>3 else ""})
    return rows,cols,selections,increments,group

def add_sp_identifier_options(kind: str, fields, rows):
    """Expose high-cardinality SP identifiers as row dimensions only."""
    if kind.upper()!="SP": return
    available={str(name).upper() for name in fields}
    for field,label in SP_EXTRA_DIMENSIONS:
        if field not in available: continue
        if any(item.get("field","").upper()==field for item in rows): continue
        rows.append({"id":f"EXTRA:{field}","label":label,"field":field,"command":"L","descField":"","relation":""})

def cnv_values(raw: bytes) -> dict[str,str]:
    lines=raw.decode("cp1252","replace").splitlines()
    result={}; ranges=[]
    for line in lines[1:]:
        if not line.strip(): continue
        label=line[9:59].strip() if len(line)>9 else ""
        codepart=line[60:].strip() if len(line)>60 else ""
        codes=[part.strip() for part in re.split(r"[,;]",codepart) if part.strip()]
        if not codes:
            tokens=line.split()
            codes=tokens[2:] if len(tokens)>2 else []
            label=" ".join(tokens[1:2]) if not label and len(tokens)>1 else label
        for code in codes:
            code=code.strip()
            match=re.fullmatch(r"([A-Za-z0-9]+)\s*-\s*([A-Za-z0-9]+)",code)
            if match:
                ranges.append((match.group(1),match.group(2),label or code)); continue
            result.setdefault(code,label or code)
            if len(code)>1: result.setdefault(code[:1],label or code)
    result["\x00ranges"]=ranges
    return result

def cnv_label(mapping: dict[str,Any], code: str):
    if code in mapping: return mapping[code]
    for start,end,label in mapping.get("\x00ranges",[]):
        try:
            if int(start)<=int(code)<=int(end): return label
        except ValueError:
            if len(start)==len(end)==len(code) and start<=code<=end: return label
    return code

def safe_archive_name(name: str):
    if not isinstance(name,str) or not name or len(name)>600 or "\x00" in name:
        return None
    normalized=name.replace("\\","/")
    posix=PurePosixPath(normalized); windows=PureWindowsPath(name)
    parts=normalized.split("/")
    if posix.is_absolute() or windows.is_absolute() or windows.drive or any(part in {"", ".", ".."} or ":" in part for part in parts):
        return None
    return normalized,parts

def relation_mapping(system: str, option):
    relation=(option or {}).get("relation","")
    safe_relation=safe_archive_name(relation)
    if safe_relation is None: return {}
    normalized_relation,relation_parts=safe_relation
    rel=PurePosixPath(normalized_relation)
    extension=rel.suffix.lower()
    if extension not in {".cnv",".dbf"}: return {}
    archive=UPLOADS/"DEFINICOES"/"originais"/f"TAB_{system}.zip"
    if not archive.is_file() or archive.stat().st_size>512*1024*1024: return {}
    target=cache_target("relation-mappings",{"archive":cache_file_identity(archive),"relation":relation.lower(),"descField":(option or {}).get("descField","")})
    cached=cache_read(target)
    if isinstance(cached,dict) and isinstance(cached.get("mapping"),dict): return cached["mapping"]
    with zipfile.ZipFile(archive) as z:
        infos=z.infolist()
        if len(infos)>50000: return {}
        normalized_infos=[]
        for info in infos:
            safe_name=safe_archive_name(info.filename)
            if safe_name is None or info.is_dir() or stat.S_ISLNK(info.external_attr >> 16): continue
            normalized_infos.append((info,*safe_name))
        matches=[entry for entry in normalized_infos if entry[1].lower()==normalized_relation.lower()]
        if not matches:
            matches=[entry for entry in normalized_infos if PurePosixPath(entry[1]).name.lower()==rel.name.lower()]
        if len(matches)!=1: return {}
        info,member,member_parts=matches[0]
        if PurePosixPath(member).suffix.lower()!=extension: return {}
        maximum_size=64*1024*1024 if extension==".cnv" else 256*1024*1024
        if info.file_size>maximum_size or (info.compress_size>0 and info.file_size>max(info.compress_size*2000, 64*1024*1024)): return {}
        raw=z.read(info)
    reference_root=(UPLOADS/"DEFINICOES"/system/"referencias").resolve()
    out=reference_root.joinpath(*member_parts).resolve()
    if not out.is_relative_to(reference_root): return {}
    out.parent.mkdir(parents=True,exist_ok=True)
    if not out.is_file() or out.stat().st_size!=len(raw):
        fd,temporary=tempfile.mkstemp(prefix="relation-",suffix=".part",dir=str(out.parent))
        try:
            with os.fdopen(fd,"wb") as stream: stream.write(raw)
            os.replace(temporary,out)
        finally: Path(temporary).unlink(missing_ok=True)
    if extension==".cnv":
        mapping=cnv_values(raw)
        cache_write(target,{"mapping":mapping},max_bytes=20_000_000)
        return mapping
    if extension==".dbf":
        try:
            DBF=dbf_reader(); lookup=DBF(str(out),load=False,encoding="latin1",char_decode_errors="replace",ignore_missing_memofile=True)
            if not lookup.fields: return {}
            keyfield=lookup.fields[0].name
            desc=option.get("descField") or (lookup.fields[1].name if len(lookup.fields)>1 else keyfield)
            if desc.upper() not in {f.name.upper() for f in lookup.fields}: return {}
            mapping={str(row.get(keyfield) or "").strip():str(row.get(desc) or "").strip() for row in lookup}
            cache_write(target,{"mapping":mapping},max_bytes=20_000_000)
            return mapping
        except Exception: return {}
    return {}

def schema(relative: str):
    path=safe_file(relative); relative=path.relative_to(UPLOADS).as_posix(); system,kind,filename_match=meta(path)
    converted=safe_converted_path(relative)
    dbf_identity=cache_file_identity(converted) if converted.is_file() else None
    source_identity=cache_file_identity(path)
    fields,records=dbc_header(path)
    defname,definition,definition_source=definition_for(system,kind,fields)
    definition_identity={"sha256":hashlib.sha256(definition).hexdigest(),"source":definition_source}
    identity={"cacheVersion":2,"parser":"datasus-def-schema-v2","source":source_identity,"dbf":dbf_identity,"definition":definition_identity,"kind":kind,"system":system}
    target=cache_target("schemas",identity)
    with interprocess_lock(target.with_suffix(".lock")):
        cached=cache_read(target)
        cached_definition=cached.get("definition") if isinstance(cached,dict) else None
        if isinstance(cached,dict) and isinstance(cached_definition,dict) and cached.get("ok") is True and cached.get("sourceIdentity")==source_identity and cached_definition.get("identity")==definition_identity:
            return cached
        rows,cols,selections,increments,group=parse_def(definition,fields)
        add_sp_identifier_options(kind,[f["name"] for f in fields],rows)
        relationFiles={item.get("relation", "").lower() for collection in (rows,cols,selections,increments) for item in collection if item.get("relation", "").lower().endswith(".cnv")}
        fieldnames={f["name"].upper() for f in fields}
        municipality=municipality_field(system,fieldnames)
        result={"ok":True,"file":{"path":relative,"name":path.name,"system":system,"kind":kind,"uf":filename_match.group("uf").upper(),"year":int(filename_match.group("year")),"month":int(filename_match.group("month")) if filename_match.group("month") else None},"dbfPath":dbf_identity["path"] if dbf_identity else None,"dbfIdentity":dbf_identity,"sourceIdentity":source_identity,"definition":{"name":defname,"archive":f"uploads/DEFINICOES/originais/TAB_{system}.zip" if definition_source=="oficial" else None,"source":definition_source,"size":len(definition),"identity":definition_identity,"relationFiles":len(relationFiles)},"fields":fields,"lineOptions":rows,"columnOptions":cols,"selectionOptions":selections,"increments":increments,"groupField":group,"municipalityField":municipality,"recordCount":records}
        cache_write(target,result,max_bytes=12_000_000,keep=100)
        return result

def preset_context(relative: str):
    path=safe_file(relative); system,kind,match=meta(path); fields,_=dbc_header(path)
    defname,definition,_=definition_for(system,kind,fields)
    stable_fields=sorted(({key:str(field.get(key,"")) for key in ("name","type","length","decimals")} for field in fields),key=lambda field:field["name"].upper())
    uf=match.group("uf").upper()
    signature_data={"system":system,"kind":kind,"uf":uf,"definition":hashlib.sha256(definition).hexdigest(),"fields":stable_fields}
    signature=hashlib.sha256(json.dumps(signature_data,sort_keys=True,separators=(",",":")).encode("utf-8")).hexdigest()
    return {"signature":signature,"system":system,"kind":kind,"uf":uf,"definition":defname,"fields":fields,"file":{"path":relative,"name":path.name,"system":system,"kind":kind,"uf":uf}}

def preset_store_path():
    target=UPLOADS/".cache"/"saved-tabulations.json"
    target.parent.mkdir(parents=True,exist_ok=True)
    return target

def repair_mojibake_text(value):
    if not isinstance(value,str) or not any(marker in value for marker in ("Ã","Â","â€","ðŸ")): return value
    try: candidate=value.encode("cp1252").decode("utf-8")
    except (UnicodeEncodeError,UnicodeDecodeError): return value
    markers=("Ã","Â","â€","ðŸ")
    if sum(candidate.count(marker) for marker in markers)<sum(value.count(marker) for marker in markers): return candidate
    return value

def read_preset_store():
    try:
        data=json.loads(preset_store_path().read_text(encoding="utf-8"))
        if not isinstance(data,dict) or not isinstance(data.get("items"),list): return {"version":1,"items":[]}
        changed=False
        for item in data["items"]:
            if not isinstance(item,dict): continue
            name=repair_mojibake_text(item.get("name"))
            if name!=item.get("name"):
                item["name"]=name
                changed=True
        return data
    except (OSError,ValueError,TypeError): return {"version":1,"items":[]}

def write_preset_store(data):
    target=preset_store_path(); raw=json.dumps(data,ensure_ascii=True,separators=(",",":"))
    fd,tmp=tempfile.mkstemp(prefix="saved-tabulations-",suffix=".part",dir=str(target.parent))
    try:
        with os.fdopen(fd,"w",encoding="utf-8") as stream: stream.write(raw)
        Path(tmp).replace(target)
    finally: Path(tmp).unlink(missing_ok=True)

def validated_preset_options(relative: str, supplied):
    if not isinstance(supplied,dict): raise ValueError("A combinação não contém opções válidas.")
    context=preset_context(relative)
    defname,definition,_=definition_for(context["system"],context["kind"],context["fields"])
    rows,columns,selections,increments,group=parse_def(definition,context["fields"])
    add_sp_identifier_options(context["kind"],[field["name"] for field in context["fields"]],rows)
    row_ids={item["id"] for item in rows}; column_ids={item["id"] for item in columns}; selection_ids={item["id"] for item in selections}
    metric_ids={"FREQ","RECORDS",*(item["field"] for item in increments)}
    row=str(supplied.get("row") or "")
    column=str(supplied.get("column") or "")
    if row not in row_ids: raise ValueError("A linha escolhida não existe na definição atual.")
    if column and column not in column_ids: raise ValueError("A coluna escolhida não existe na definição atual.")
    metrics=supplied.get("metrics")
    if not isinstance(metrics,list) or not metrics or len(metrics)>50 or any(not isinstance(item,str) or item not in metric_ids for item in metrics): raise ValueError("As medidas salvas não são compatíveis com esta definição.")
    if len(set(metrics))>1 and column: raise ValueError("Para salvar mais de uma medida, deixe Colunas como Não ativa.")
    filters=supplied.get("filters",[])
    if not isinstance(filters,list) or len(filters)>300: raise ValueError("A combinação excede o limite de categorias selecionadas.")
    clean_filters=[]
    for item in filters:
        if not isinstance(item,dict): raise ValueError("Uma seleção salva está inválida.")
        option=str(item.get("option") or ""); value=str(item.get("value") or ""); mode=str(item.get("mode") or "")
        if option not in selection_ids or not value or len(value)>120 or mode not in {"include","exclude"}: raise ValueError("Uma seleção salva não é compatível com esta definição.")
        clean_filters.append({"option":option,"value":value,"mode":mode})
    column_filter=supplied.get("columnFilter")
    clean_column_filter=None
    if column_filter:
        if not isinstance(column_filter,dict): raise ValueError("O filtro de coluna salvo está inválido.")
        option=str(column_filter.get("option") or ""); value=str(column_filter.get("value") or "")
        if option!=column or option not in column_ids or not value or len(value)>120: raise ValueError("O filtro de coluna não é compatível com esta definição.")
        clean_column_filter={"option":option,"value":value}
    unclassified=str(supplied.get("unclassified") or "ignore")
    if unclassified not in {"ignore","include","discriminate"}: unclassified="ignore"
    sigtap_filters=supplied.get("sigtapFilters") or {}
    if not isinstance(sigtap_filters,dict) or len(sigtap_filters)>12 or any(not isinstance(key,str) or not isinstance(value,str) or len(key)>30 or len(value)>20 for key,value in sigtap_filters.items()):
        raise ValueError("O filtro SIGTAP da combinação é inválido.")
    clean={"row":row,"column":column,"metrics":list(dict.fromkeys(metrics)),"filters":clean_filters,"columnFilter":clean_column_filter,"suppressRows":bool(supplied.get("suppressRows",True)),"suppressColumns":bool(supplied.get("suppressColumns",True)),"testCrc":bool(supplied.get("testCrc",False)),"saveRecords":bool(supplied.get("saveRecords",False)),"unclassified":unclassified,"municipalityFilter":bool(supplied.get("municipalityFilter",False)),"sigtapFilters":sigtap_filters}
    option_by_id={item["id"]:item for group_items in (rows,columns,selections) for item in group_items}
    metric_labels={"FREQ":f"Frequência · {group.get('field') if group else 'registros'}","RECORDS":"Número de registros"}
    metric_labels.update({item["field"]:item["label"] for item in increments})
    return context,clean,{"rowLabel":option_by_id[row]["label"],"columnLabel":option_by_id[column]["label"] if column else "Não ativa","metricLabels":[metric_labels.get(item,item) for item in clean["metrics"]],"filterCount":len(clean_filters)}

def saved_presets(relative: str):
    context=preset_context(relative)
    items=[item for item in read_preset_store()["items"] if isinstance(item,dict) and item.get("signature")==context["signature"]]
    items.sort(key=lambda item:float(item.get("updatedAt",item.get("createdAt",0)) or 0),reverse=True)
    return {"ok":True,"file":context["file"],"system":context["system"],"kind":context["kind"],"uf":context["uf"],"definition":context["definition"],"presets":items[:250]}

def save_preset(payload):
    relative=str(payload.get("path") or ""); name=" ".join(repair_mojibake_text(str(payload.get("name") or "")).split())
    if not name or len(name)>80: raise ValueError("Dê um nome com até 80 caracteres para a combinação.")
    context,options,summary=validated_preset_options(relative,payload.get("options"))
    with interprocess_lock(UPLOADS/".jobs"/"storage.lock"):
        store=read_preset_store(); items=[item for item in store["items"] if isinstance(item,dict)]
        if len(items)>=250: raise ValueError("O limite de 250 combinações salvas foi atingido.")
        now=time.time()
        item={"id":secrets.token_hex(12),"name":name,"createdAt":now,"updatedAt":now,"signature":context["signature"],"system":context["system"],"kind":context["kind"],"uf":context["uf"],"definition":context["definition"],"options":options,**summary}
        items.append(item); write_preset_store({"version":1,"items":items})
    return {"ok":True,"preset":item}

def get_preset(payload):
    context=preset_context(str(payload.get("path") or "")); preset_id=str(payload.get("preset_id") or "")
    item=next((entry for entry in read_preset_store()["items"] if isinstance(entry,dict) and entry.get("id")==preset_id and entry.get("signature")==context["signature"]),None)
    if not item: raise ValueError("Esta combinação não é compatível com o arquivo selecionado ou foi removida.")
    _,options,_=validated_preset_options(str(payload.get("path") or ""),item.get("options"))
    return {"ok":True,"preset":{"id":item["id"],"name":item["name"],"options":options}}

def delete_preset(payload):
    context=preset_context(str(payload.get("path") or "")); preset_id=str(payload.get("preset_id") or "")
    with interprocess_lock(UPLOADS/".jobs"/"storage.lock"):
        store=read_preset_store(); items=[item for item in store["items"] if isinstance(item,dict)]
        kept=[item for item in items if not (item.get("id")==preset_id and item.get("signature")==context["signature"])]
        if len(kept)==len(items): raise ValueError("A combinação não foi encontrada para este tipo de arquivo.")
        write_preset_store({"version":1,"items":kept})
    return {"ok":True,"deleted":1}

def category_values(payload):
    raw_sources=payload.get("sources")
    if raw_sources is None: raw_sources=[{"path":payload.get("path",""),"dbfPath":payload.get("dbfPath")}]
    if not isinstance(raw_sources,list) or not 1<=len(raw_sources)<=100: raise ValueError("A lista de bases para carregar filtros é inválida.")
    sources=[]
    for entry in raw_sources:
        if not isinstance(entry,dict): raise ValueError("Uma das bases selecionadas é inválida.")
        relative=str(entry.get("path") or ""); source=safe_file(relative); current_system,current_kind,filename_match=meta(source); current_uf=filename_match.group("uf").upper()
        if sources and (current_system,current_kind,current_uf)!=(sources[0]["system"],sources[0]["kind"],sources[0]["uf"]): raise ValueError("Os filtros precisam pertencer à mesma família de arquivos.")
        canonical_relative=source.relative_to(UPLOADS).as_posix()
        path=safe_dbf(entry.get("dbfPath") or converted_relative(canonical_relative),canonical_relative)
        _,_,_,current_fields=dbf_layout(path)
        if sources and (set(current_fields)!=set(sources[0]["fields"]) or any((current_fields[name]["type"],current_fields[name]["length"],current_fields[name]["decimals"])!=(info["type"],info["length"],info["decimals"]) for name,info in sources[0]["fields"].items())): raise ValueError(f"O arquivo {source.name} possui campos diferentes dos demais selecionados.")
        sources.append({"source":source,"path":path,"system":current_system,"kind":current_kind,"uf":current_uf,"fields":current_fields})
    system,kind=sources[0]["system"],sources[0]["kind"]
    fields=sources[0]["fields"]
    defname,definition,_=definition_for(system,kind,[{"name":name,**info} for name,info in fields.items()])
    lines,columns,selections,_,_=parse_def(definition,[{"name":name,**info} for name,info in fields.items()])
    add_sp_identifier_options(kind,fields.keys(),lines)
    groups={"line":lines,"column":columns,"selection":selections}
    option_type=str(payload.get("optionType","column"))
    if option_type not in groups: raise ValueError("Tipo de categoria inválido.")
    option=next((item for item in groups[option_type] if item["id"]==payload.get("option")),None)
    if not option: raise ValueError("Escolha uma variável disponível na definição.")
    field=option["field"]
    munfield=municipality_field(system,fields)
    municipality=municipality_code(payload,fields,munfield)
    usemun=bool(municipality)
    archive=UPLOADS/"DEFINICOES"/"originais"/f"TAB_{system}.zip"
    identity={"cacheVersion":9,"dbfs":[cache_file_identity(item["path"]) for item in sources],"option":option["id"],"type":option_type,"municipalityCode":municipality,"definition":cache_file_identity(archive) if archive.is_file() else defname}
    target=cache_target("category-values",identity)
    with interprocess_lock(target.with_suffix(".lock")):
        cached=cache_read(target)
        if cached is not None: return cached
        names=[field]
        values=set(); truncated=False
        for item in sources:
            for record in iter_dbf_fields(item["path"],names,pre_filter=(munfield,municipality) if usemun else None):
                value=record[0]
                if not value: continue
                if value not in values:
                    if len(values)>=5000: truncated=True
                    else: values.add(value)
        mapping=relation_mapping(system,option)
        ordered=sorted(values,key=lambda value:(cnv_label(mapping,value).casefold(),value))
        result={"ok":True,"option":option["id"],"optionType":option_type,"field":field,"values":[{"value":value,"label":cnv_label(mapping,value)} for value in ordered],"truncated":truncated}
        cache_write(target,result)
        return result

def column_values(payload):
    payload={**payload,"optionType":"column"}
    return category_values(payload)

def category_is_classified(mapping: dict[str,Any], code: str) -> bool:
    if not mapping: return True
    if code in mapping: return True
    for start,end,_label in mapping.get("\x00ranges",[]):
        try:
            if int(start)<=int(code)<=int(end): return True
        except ValueError:
            if len(start)==len(end)==len(code) and start<=code<=end: return True
    return False

def verify_dbc_against_dbf(source: Path, dbf: Path):
    """Re-expand a DBC and compare the DBF records to the converted copy."""
    import hashlib
    expanded=Path(decompress(source))
    try:
        _,head_a,record_a,_=dbf_layout(expanded)
        _,head_b,record_b,_=dbf_layout(dbf)
        if head_a!=head_b or record_a!=record_b: raise ValueError(f"A verificação de integridade falhou para {source.name}: estrutura DBF diferente.")
        def digest(path,offset):
            value=hashlib.sha256()
            with path.open("rb") as stream:
                stream.seek(offset)
                for chunk in iter(lambda:stream.read(1024*1024),b""): value.update(chunk)
            return value.digest()
        if digest(expanded,head_a)!=digest(dbf,head_b): raise ValueError(f"A verificação de integridade falhou para {source.name}: os registros do DBC não correspondem ao DBF convertido.")
    finally: expanded.unlink(missing_ok=True)

def save_dbf_records(source_dbfs: list[Path], indexes_by_file: list[list[int]], token: str):
    target=UPLOADS/"RESULTADOS"/(token+".dbf")
    target.parent.mkdir(parents=True,exist_ok=True)
    total_records=sum(map(len,indexes_by_file))
    with source_dbfs[0].open("rb") as inp:
        header=bytearray(inp.read(32))
        header_len=int.from_bytes(header[8:10],"little")
        record_len=int.from_bytes(header[10:12],"little")
        inp.seek(0); full_header=bytearray(inp.read(header_len))
        full_header[4:8]=total_records.to_bytes(4,"little")
        with target.open("wb") as out:
            out.write(full_header)
            for dbf,indexes in zip(source_dbfs,indexes_by_file):
                with dbf.open("rb") as current:
                    _,current_header,current_record,_=dbf_layout(dbf)
                    if current_header!=header_len or current_record!=record_len: raise ValueError("Os DBFs selecionados não têm a mesma estrutura.")
                    for index in indexes:
                        current.seek(header_len+index*record_len)
                        record=current.read(record_len)
                        if len(record)!=record_len: raise ValueError("Não foi possível salvar todos os registros selecionados.")
                        out.write(record)
            out.write(b"\x1a")
    return target

def _report_code(value: str, width: int) -> str:
    digits=re.sub(r"\D", "", str(value or ""))
    return digits.zfill(width)[-width:] if digits else ""

def _report_relation_index(mapping: dict[str,Any], width: int) -> dict[str,str]:
    result={}
    for code,label in mapping.items():
        if not isinstance(code,str) or code.startswith("\x00"):
            continue
        normalized=_report_code(code,width)
        if normalized:
            result.setdefault(normalized,str(label or "").strip())
    return result

def _report_exact_relation_index(mapping: dict[str,Any], width: int) -> dict[str,str]:
    """Use official fixed-width alphanumeric codes, excluding CNV prefix aliases."""
    result={}
    pattern=re.compile(rf"\A[A-Za-z0-9]{{{width}}}\Z")
    for code,label in mapping.items():
        if isinstance(code,str) and pattern.fullmatch(code):
            result.setdefault(code,str(label or "").strip())
    return result

def _report_definition_options(definition: bytes) -> list[dict[str,str]]:
    import csv, io
    result=[]
    for row in csv.reader(io.StringIO(definition.decode("cp1252","replace")),delimiter=","):
        if len(row)<4: continue
        field=row[1].strip().strip('"').upper()
        relation=row[3].strip().strip('"').replace("\\","/")
        if field and relation:
            result.append({"field":field,"descField":row[2].strip().strip('"'),"relation":relation})
    return result

def _report_filter_categories(mapping: dict[str,Any], width: int) -> list[dict[str,str]]:
    categories=[{"value":code,"label":_report_label(label)} for code,label in _report_exact_relation_index(mapping,width).items() if _report_label(label)]
    seen={item["value"] for item in categories}
    for start,end,label in mapping.get("\x00ranges",[]):
        start=str(start).strip().upper().zfill(width); end=str(end).strip().upper().zfill(width)
        if not re.fullmatch(rf"\d{{{width}}}",start) or not re.fullmatch(rf"\d{{{width}}}",end) or int(start)>int(end): continue
        value=f"__RANGE__:{start}:{end}"
        clean=_report_label(label)
        if value not in seen and clean:
            seen.add(value); categories.append({"value":value,"label":clean})
    categories.sort(key=lambda item:(item["label"].casefold(),item["value"]))
    return categories

def _report_expand_filter_values(raw_values, spec: dict[str,Any], mapping: dict[str,Any]) -> list[str]:
    if isinstance(raw_values,(str,int,float)): raw_values=[raw_values]
    if not isinstance(raw_values,(list,tuple)) or len(raw_values)>500:
        raise ValueError(f"O filtro {spec['label'].lower()} é inválido.")
    width=int(spec["width"]); valid_exact=_report_exact_relation_index(mapping,width); selected=set()
    pattern=re.compile(rf"\A[A-Za-z0-9]{{1,{width}}}\Z")
    for raw_value in raw_values:
        raw=str(raw_value or "").strip().upper()
        if not raw: continue
        if raw.startswith("__RANGE__:"):
            match=re.fullmatch(rf"__RANGE__:(\d{{{width}}}):(\d{{{width}}})",raw)
            if not match: raise ValueError(f"O filtro {spec['label'].lower()} é inválido.")
            start,end=match.groups()
            official_ranges={(str(a).zfill(width),str(b).zfill(width)) for a,b,_ in mapping.get("\x00ranges",[])}
            if (start,end) not in official_ranges or int(end)-int(start)>20000:
                raise ValueError(f"A categoria selecionada em {spec['label'].lower()} não consta na definição oficial.")
            for number in range(int(start),int(end)+1):
                code=str(number).zfill(width)
                if code not in valid_exact: selected.add(code)
        else:
            if not pattern.fullmatch(raw): raise ValueError(f"O filtro {spec['label'].lower()} é inválido.")
            code=raw.zfill(width)
            if not category_is_classified(mapping,code):
                raise ValueError(f"Uma das categorias de {spec['label'].lower()} não consta na definição oficial desta base.")
            selected.add(code)
        if len(selected)>20000: raise ValueError(f"A seleção de {spec['label'].lower()} ficou ampla demais. Escolha menos categorias.")
    return sorted(selected)

CNES_VACCINE_ROOMS_REPORT_ID="cnes-salas-imunizacao"
CNES_SMALL_PHILANTHROPIC_HOSPITALS_REPORT_ID="cnes-hospitais-pequeno-porte-filantropicos"
CNES_ST_DIRECTORY="/dissemin/publicos/CNES/200508_/Dados/ST"

def _cnes_st_national_competencies(year: int) -> list[int]:
    """List CNES ST months published for every Brazilian state and the Federal District."""
    if type(year) is not int or not 2005<=year<=date.today().year:
        raise ValueError("Selecione um ano válido para consultar a estrutura do CNES.")
    target=cache_target("cnes-st-national-months",{"version":1,"year":year})
    cached=cache_read(target)
    if isinstance(cached,dict) and isinstance(cached.get("months"),list) and time.time()-float(cached.get("fetched_at",0))<6*3600:
        return sorted({int(month) for month in cached["months"] if str(month).isdigit() and 1<=int(month)<=12})
    ftp=FTP("ftp.datasus.gov.br",timeout=30)
    try:
        ftp.login(); ftp.set_pasv(True)
        listing=ftp.nlst(CNES_ST_DIRECTORY)
        expression=re.compile(r"(?:^|/)ST([A-Z]{2})"+re.escape(f"{year%100:02d}")+r"(\d{2})\.dbc$",re.I)
        states=set(PREDEFINED_UF_CODES)
        found={state:set() for state in states}
        for item in listing:
            match=expression.search(str(item).replace("\\","/"))
            if not match: continue
            state=match.group(1).upper(); month=int(match.group(2))
            if state in found and 1<=month<=12: found[state].add(month)
        months=sorted(set.intersection(*(found[state] for state in states))) if states else []
        cache_write(target,{"fetched_at":time.time(),"months":months},max_bytes=20_000,keep=30)
        return months
    except Exception as exc:
        if isinstance(cached,dict) and isinstance(cached.get("months"),list):
            return sorted({int(month) for month in cached["months"] if str(month).isdigit() and 1<=int(month)<=12})
        raise ValueError(f"Não foi possível consultar as competências nacionais do CNES no DATASUS: {exc}") from exc
    finally:
        try: ftp.close()
        except OSError: pass

def _cnes_st_competencies(uf: str, year: int) -> list[int]:
    """List monthly CNES establishment files actually published on the official FTP."""
    uf=str(uf or "").strip().upper()
    if uf not in PREDEFINED_UF_CODES or not isinstance(year,int) or not 2005<=year<=date.today().year:
        raise ValueError("Selecione uma UF e um ano válidos para consultar a estrutura do CNES.")
    target=cache_target("cnes-st-months",{"version":1,"uf":uf,"year":year})
    cached=cache_read(target)
    if isinstance(cached,dict) and isinstance(cached.get("months"),list) and time.time()-float(cached.get("fetched_at",0))<6*3600:
        return sorted({int(month) for month in cached["months"] if str(month).isdigit() and 1<=int(month)<=12})
    ftp=FTP("ftp.datasus.gov.br",timeout=20)
    try:
        ftp.login(); ftp.set_pasv(True)
        pattern=f"{CNES_ST_DIRECTORY}/ST{uf}{year%100:02d}*.dbc"
        try:
            matches=ftp.nlst(pattern)
        except Exception:
            # Some FTP mirrors do not expand wildcards; list and filter locally.
            matches=ftp.nlst(CNES_ST_DIRECTORY)
        expression=re.compile(rf"(?:^|/)ST{re.escape(uf)}{year%100:02d}(\d{{2}})\.dbc$",re.I)
        months=sorted({int(match.group(1)) for item in matches if (match:=expression.search(str(item).replace("\\","/"))) and 1<=int(match.group(1))<=12})
        cache_write(target,{"fetched_at":time.time(),"months":months},max_bytes=20_000,keep=120)
        return months
    except Exception as exc:
        if isinstance(cached,dict) and isinstance(cached.get("months"),list):
            return sorted({int(month) for month in cached["months"] if str(month).isdigit() and 1<=int(month)<=12})
        raise ValueError(f"Não foi possível consultar as competências do CNES no DATASUS: {exc}") from exc
    finally:
        try: ftp.close()
        except OSError: pass

def _report_label(value: Any) -> str:
    """Clean a few legacy DATASUS relation-table encoding artifacts for display."""
    label=repair_mojibake_text(str(value or "")).strip()
    label=label.replace("\u00b6\u00dd","ª").replace("¦","ª").replace("\ufffd","ª")
    label=label.replace("Jo\u0084o","João").replace("JO\u0084O","JOÃO").replace("Jo\ufffdo","João")
    label=re.sub(r"\s*\?\s*(?=\d+\s*ª?\s+LINHA)"," – ",label,flags=re.I)
    label=re.sub(r"(\d+)[\u00b6\u00dd¦\ufffd]+(?=\s+LINHA)",r"\1ª",label,flags=re.I)
    label=re.sub(r"[\x00-\x1f\x7f-\x9f]+"," ",label)
    return re.sub(r"\s+"," ",label).strip()

def predefined_filter_options(payload: dict[str,Any]):
    """Return optional filters backed by official categories in the SIA definition."""
    if payload.get("report")==CNES_SMALL_PHILANTHROPIC_HOSPITALS_REPORT_ID:
        year=payload.get("year")
        if not isinstance(year,int) or not 2005<=year<=date.today().year:
            raise ValueError("Selecione um ano entre 2005 e o ano atual.")
        try: months=_cnes_st_national_competencies(year)
        except ValueError:
            snapshot=_cnes_small_hpp_snapshot_path(year,9)
            if not snapshot.is_file(): raise
            months=[9]
        snapshot=_cnes_small_hpp_snapshot_path(year,9)
        if snapshot.is_file() and 9 not in months: months.append(9)
        return {"ok":True,"report":CNES_SMALL_PHILANTHROPIC_HOSPITALS_REPORT_ID,"year":year,"months":sorted(set(months))}
    if payload.get("report") in {"sia-apac-oncologia","sia-apac-dialise","sia-raas-caps"}:
        uf=str(payload.get("uf") or "").strip().upper()
        if uf not in PREDEFINED_UF_CODES:
            raise ValueError("Selecione uma unidade da Federação válida.")
        prefix=PREDEFINED_UF_CODES[uf]
        municipalities=_sinan_ibge_municipalities()
        managers=[{"value":code,"label":f"{name} · {code}"} for code,name in municipalities.items() if code.startswith(prefix)]
        managers.append({"value":prefix+"0000","label":f"Gestão estadual · {PREDEFINED_UF_NAMES[uf]}"})
        managers.sort(key=lambda item:(item["label"].casefold(),item["value"]))
        return {"ok":True,"uf":uf,"apacManagers":managers}
    if payload.get("report") in {"pqavs-aplicacoes-estabelecimento","sinasc-maternidades",CNES_VACCINE_ROOMS_REPORT_ID}:
        uf=str(payload.get("uf") or "").strip().upper()
        result={"ok":True,"uf":uf,
            "cnesManagementTypes":[
                {"value":"MUNICIPAL","label":"Gestão municipal"},
                {"value":"ESTADUAL","label":"Gestão estadual"},
                {"value":"DUPLA","label":"Dupla gestão"},
                {"value":"NAO_INFORMADA","label":"Gestão não informada no CNES"},
            ]}
        if payload.get("report")==CNES_VACCINE_ROOMS_REPORT_ID and payload.get("year") is not None:
            year=payload.get("year")
            if not isinstance(year,int) or not 2005<=year<=date.today().year:
                raise ValueError("Selecione um ano entre 2005 e o ano atual.")
            result["months"]=_cnes_st_competencies(uf,year)
        return result
    if payload.get("report") in {"sinan-dengue","sinan-chikungunya","sinan-zika"}:
        return {"ok":True,"uf":"PA",
            "cnesManagementTypes":[
                {"value":"MUNICIPAL","label":"Gestão municipal"},
                {"value":"ESTADUAL","label":"Gestão estadual"},
                {"value":"DUPLA","label":"Dupla gestão"},
                {"value":"NAO_INFORMADA","label":"Gestão não identificada"},
            ],
            "cnesNatureGroups":[
                {"value":"PUBLICO","label":"Natureza pública"},
                {"value":"PRIVADO","label":"Natureza privada"},
                {"value":"SEM_FINS_LUCRATIVOS","label":"Sem fins lucrativos"},
                {"value":"PESSOA_FISICA","label":"Pessoa física"},
                {"value":"OUTROS","label":"Outras naturezas"},
                {"value":"NAO_INFORMADA","label":"Natureza não identificada"},
            ]}
    if payload.get("report")=="sih-rd-producao":
        return predefined_sih_filter_options(payload)
    if payload.get("report")=="sih-rd-rejeicoes":
        return predefined_sih_filter_options(payload)
    if payload.get("report")=="sih-rd-fluxo":
        return predefined_sih_filter_options(payload)
    if payload.get("report")=="sih-rd-ocupacao":
        return predefined_sih_occupancy_filter_options(payload)
    if payload.get("report")=="sih-sp-profissionais":
        return predefined_sih_sp_filter_options(payload)
    if payload.get("report")=="sim-mortalidade-infantil":
        causes=_sim_cid_names()
        sim_causes=[{"value":code,"label":f"{code} · {name}"} for code,name in sorted(causes.items()) if re.fullmatch(r"[A-Z]\d{2}",str(code)) and str(name).strip()]
        sim_causes.append({"value":"NI","label":"Não informada · sem código CID-10"})
        return {"ok":True,"simCauses":sim_causes}
    uf=str(payload.get("uf") or "").strip().upper()
    if uf not in PREDEFINED_UF_CODES:
        raise ValueError("Selecione uma unidade da Federação válida.")
    archive_path=ensure_archive("SIA")
    cache=cache_target("predefined-filter-options",{"version":4,"archive":cache_file_identity(archive_path),"uf":uf})
    cached=cache_read(cache)
    if isinstance(cached,dict) and cached.get("ok") is True:
        return cached
    _,definition=archive_def("SIA","PA")
    if definition is None:
        raise RuntimeError("A definição oficial da produção ambulatorial não está disponível.")
    fields=[{"name":spec["field"]} for spec in PREDEFINED_FILTER_SPECS]
    rows,columns,selections,_,_=parse_def(definition,fields)
    options=rows+columns+selections
    result={"ok":True,"uf":uf}
    for spec in PREDEFINED_FILTER_SPECS:
        option=next((item for item in options if item.get("field")==spec["field"] and item.get("relation","").lower()==spec["relation"].lower()),None)
        if option is None and spec.get("auxiliaryRelation"):
            # PA_TPFIN is marked as an auxiliary field in the official DEF,
            # so its relation must be resolved directly from the official CNV.
            option={"field":spec["field"],"relation":spec["relation"]}
        mapping=relation_mapping("SIA",option) if option else {}
        exact=_report_exact_relation_index(mapping,spec["width"])
        prefix=PREDEFINED_UF_CODES[uf]
        categories=[]
        for code,label in exact.items():
            if not label or (spec.get("stateScoped") and not code.startswith(prefix)): continue
            clean_label=_report_label(label)
            if spec.get("stateScoped") and not clean_label.startswith(code):
                clean_label=re.sub(r"^\d{6}\s*[·-]?\s*","",clean_label)
                clean_label=f"{code} · {clean_label}"
            categories.append({"value":code,"label":clean_label})
        categories.sort(key=lambda item:(item["label"].casefold(),item["value"]))
        result[spec["response"]]=categories
    cache_write(cache,result,max_bytes=5_000_000,keep=32)
    return result

def predefined_sih_filter_options(payload: dict[str,Any]):
    """Return optional hospital report filters from the official RD definition."""
    uf=str(payload.get("uf") or "").strip().upper()
    if uf not in PREDEFINED_UF_CODES:
        raise ValueError("Selecione uma unidade da Federação válida.")
    archive_path=ensure_archive("SIH")
    cache=cache_target("predefined-sih-filter-options",{"version":2,"archive":cache_file_identity(archive_path),"uf":uf})
    cached=cache_read(cache)
    if isinstance(cached,dict) and cached.get("ok") is True:
        return cached
    _,definition=archive_def("SIH","RD")
    if definition is None:
        raise RuntimeError("A definição oficial de AIH reduzida não está disponível.")
    options=_report_definition_options(definition)
    result={"ok":True,"uf":uf}
    prefix=PREDEFINED_UF_CODES[uf]
    for spec in PREDEFINED_SIH_FILTER_SPECS:
        option=next((item for item in options if item.get("field")==spec["field"] and item.get("relation","").lower()==spec["relation"].lower()),None)
        mapping=relation_mapping("SIH",option) if option else {}
        categories=_report_filter_categories(mapping,spec["width"])
        if spec.get("stateScoped"):
            categories=[item for item in categories if item["value"].startswith(prefix)]
        result[spec["response"]]=categories
    cache_write(cache,result,max_bytes=5_000_000,keep=32)
    return result

def predefined_sih_occupancy_filter_options(payload: dict[str,Any]):
    """Expose the hospital-definition filters plus the official bed specialty."""
    uf=str(payload.get("uf") or "").strip().upper()
    if uf not in PREDEFINED_UF_CODES:
        raise ValueError("Selecione uma unidade da Federação válida.")
    archive_path=ensure_archive("SIH")
    cache=cache_target("predefined-sih-occupancy-filter-options",{"version":4,"archive":cache_file_identity(archive_path),"uf":uf})
    cached=cache_read(cache)
    if isinstance(cached,dict) and cached.get("ok") is True:
        return cached
    _,definition=archive_def("SIH","RD")
    if definition is None:
        raise RuntimeError("A definição oficial de AIH reduzida não está disponível.")
    options=_report_definition_options(definition)
    result={"ok":True,"uf":uf}
    prefix=PREDEFINED_UF_CODES[uf]
    for spec in PREDEFINED_SIH_OCCUPANCY_FILTER_SPECS:
        option=next((item for item in options if item.get("field")==spec["field"] and item.get("relation","").lower()==spec["relation"].lower()),None)
        mapping=relation_mapping("SIH",option) if option else {}
        categories=_report_filter_categories(mapping,spec["width"])
        if spec.get("stateScoped"):
            categories=[item for item in categories if item["value"].startswith(prefix)]
        result[spec["response"]]=categories
    cache_write(cache,result,max_bytes=5_000_000,keep=32)
    return result

def predefined_sih_sp_filter_options(payload: dict[str,Any]):
    """Return SIH/SP filters plus CNES dimensions missing from the SP file."""
    uf=str(payload.get("uf") or "").strip().upper()
    if uf not in PREDEFINED_UF_CODES:
        raise ValueError("Selecione uma unidade da Federação válida.")
    archive_path=ensure_archive("SIH")
    cache=cache_target("predefined-sih-sp-filter-options",{"version":7,"archive":cache_file_identity(archive_path),"uf":uf})
    cached=cache_read(cache)
    if isinstance(cached,dict) and cached.get("ok") is True:
        return cached
    _,definition=archive_def("SIH","SP")
    if definition is None:
        raise RuntimeError("A definição oficial dos serviços profissionais (SP) não está disponível.")
    options=_report_definition_options(definition)
    result={"ok":True,"uf":uf}
    prefix=PREDEFINED_UF_CODES[uf]
    for spec in PREDEFINED_SIH_SP_FILTER_SPECS:
        option=next((item for item in options if item.get("field")==spec["field"] and item.get("relation","").lower()==spec["relation"].lower()),None)
        mapping=relation_mapping("SIH",option) if option else {}
        categories=_report_filter_categories(mapping,spec["width"])
        if spec["key"]=="professionalCbo":
            unique={}
            for item in categories:
                code=re.sub(r"\D","",item["value"])
                if not re.fullmatch(r"\d{6}",code) or code in unique: continue
                unique[code]={"value":code,"label":item["label"]}
            categories=sorted(unique.values(),key=lambda item:(item["label"].casefold(),item["value"]))
        if spec.get("stateScoped"):
            categories=[item for item in categories if item["value"].startswith(prefix)]
        result[spec["response"]]=categories
    result["cnesManagementTypes"]=[
        {"value":"MUNICIPAL","label":"Municipal"},
        {"value":"ESTADUAL","label":"Estadual"},
        {"value":"DUPLA","label":"Dupla"},
        {"value":"NAO_INFORMADA","label":"Não informada no CNES"},
    ]
    result["cnesNatureGroups"]=[
        {"value":"PUBLICO","label":"Público"},
        {"value":"PRIVADO","label":"Privado"},
        {"value":"SEM_FINS_LUCRATIVOS","label":"Sem fins lucrativos"},
        {"value":"PESSOA_FISICA","label":"Pessoa física"},
        {"value":"OUTROS","label":"Outros tipos de natureza jurídica"},
        {"value":"NAO_INFORMADA","label":"Não informada no CNES"},
    ]
    _,rd_definition=archive_def("SIH","RD")
    rd_options=_report_definition_options(rd_definition) if rd_definition else []
    nature_option=next((item for item in rd_options if item.get("field")=="NAT_JUR" and item.get("relation","").lower()=="cnv/natjur.cnv"),None)
    nature_mapping=relation_mapping("SIH",nature_option) if nature_option else {}
    result["cnesLegalNatures"]=_report_filter_categories(nature_mapping,4)
    result["cnesHospitalSUS"]=[
        {"value":"SIM","label":"Sim · possui atendimento hospitalar SUS"},
        {"value":"NAO","label":"Não · sem atendimento hospitalar SUS"},
        {"value":"NAO_INFORMADO","label":"Sem informação no CNES atual"},
    ]
    cache_write(cache,result,max_bytes=5_000_000,keep=32)
    return result

def _sigtap_unmatched_codes(dbf: Path, field: str, competence: str, version: str) -> dict[str,Any]:
    """Audit distinct source codes against the complete SIGTAP table, not the chosen subset."""
    target=cache_target("sigtap-unmatched",{"dbf":cache_file_identity(dbf),"field":field,"competence":competence,"version":version})
    cached=cache_read(target)
    if isinstance(cached,dict) and "count" in cached: return cached
    published,_=sigtap_matching_codes(competence,{})
    missing=set()
    for (raw,) in iter_dbf_fields(dbf,[field]):
        code=_report_code(raw,10)
        if code and code not in published: missing.add(code)
    result={"count":len(missing),"codes":sorted(missing)[:30],"truncated":len(missing)>30}
    cache_write(target,result,max_bytes=5000,keep=100)
    return result


def _sigtap_procedure_filter(payload: dict[str,Any], year: int, month: int, fields: set[str] | dict, field: str, dbf: Path | None=None):
    """Return an exact-competence DBF prefilter; codes are unique before scanning."""
    selected=payload.get("sigtapFilters") or {}
    if not isinstance(selected,dict): raise ValueError("O filtro SIGTAP é inválido.")
    if not selected: return None,None
    if field not in fields: raise ValueError(f"Esta base não possui {field} para cruzar com o SIGTAP.")
    if len(selected)>12: raise ValueError("Selecione menos atributos SIGTAP.")
    competence=f"{year:04d}{month:02d}"
    try:
        codes,status=sigtap_matching_codes(competence,selected)
    except Exception as exc:
        raise ValueError(f"Não foi possível obter o SIGTAP da competência {month:02d}/{year} para o cruzamento: {exc}") from exc
    if dbf is not None:
        status={**status,"unmatched":_sigtap_unmatched_codes(dbf,field,competence,status["sha256"]),"unmatchedSource":dbf.name}
    return (field,sorted(codes) if codes else ["!"]),{**status,"matchingCodes":len(codes)}


def _attach_sigtap_source(result: dict[str,Any], status: dict[str,Any] | None):
    if not status: return
    result["sigtapSource"]=status
    month=status["competence"]
    message=f"Filtro SIGTAP: {status['matchingCodes']:,} código(s) elegível(is) na competência {month[4:6]}/{month[:4]}; tabela carregada em {status['loadedAt']}.".replace(",",".")
    unmatched=status.get("unmatched") or {}
    if unmatched.get("count"):
        message+=f" A base {status.get('unmatchedSource','consultada')} contém {unmatched['count']} código(s) de procedimento sem correspondência nessa competência: {', '.join(unmatched['codes'])}{' e outros' if unmatched.get('truncated') else ''}. Esses registros não entraram no recorte SIGTAP."
    elif unmatched:
        message+=" Todos os códigos de procedimento dessa base têm correspondência no SIGTAP da competência."
    other=status.get("unmatchedOther") or {}
    if other.get("count"):
        message+=f" A base {status.get('unmatchedOtherSource','adicional')} contém {other['count']} código(s) sem correspondência: {', '.join(other['codes'])}{' e outros' if other.get('truncated') else ''}."
    if status.get("warning"): message+=f" {status['warning']}"
    result.setdefault("notes",[]).append(message)


def _sinan_code(value: Any) -> str:
    raw=str(value or "").strip().lower()
    if raw in {"", "nan", "none", "null", "na"}: return ""
    return raw[:-2] if re.fullmatch(r"\d+\.0",raw) else raw

SINAN_DENGUE_ARCHIVE_HOST="s3.sa-east-1.amazonaws.com"
SINAN_DENGUE_ARCHIVE_MAX_BYTES=512*1024*1024
SINAN_DENGUE_CSV_MAX_BYTES=2*1024*1024*1024
SINAN_AGRAVOS={
    "sinan-dengue":{"folder":"Dengue","prefix":"DENG","icd":"a90","label":"dengue"},
    "sinan-chikungunya":{"folder":"Chikungunya","prefix":"CHIK","icd":"a920","label":"chikungunya"},
    "sinan-zika":{"folder":"Zikavirus","prefix":"ZIKA","icd":"a928","label":"Zika"},
}

def _sinan_dengue_archive(year: int, report_id: str="sinan-dengue", progress=None):
    """Download an approved annual public-health bundle from its fixed HTTPS source."""
    year_code=f"{year % 100:02d}"
    source_name="SIM" if report_id=="sim-mortalidade" else "SINAN"
    config=SINAN_AGRAVOS.get(report_id)
    if report_id=="sim-mortalidade":
        filename=f"Mortalidade_Geral_{year}_csv.zip"
        member_name=f"Mortalidade_Geral_{year}.csv"
        url=f"https://{SINAN_DENGUE_ARCHIVE_HOST}/ckan.saude.gov.br/SIM/csv/{filename}"
    else:
        if config is None: raise ValueError("Fonte oficial não reconhecida.")
        filename=f"{config['prefix']}BR{year_code}.csv.zip"
        member_name=f"{config['prefix']}BR{year_code}.csv"
        url=f"https://{SINAN_DENGUE_ARCHIVE_HOST}/ckan.saude.gov.br/SINAN/{config['folder']}/csv/{filename}"
    folder=UPLOADS/".cache"/"sinan-source"
    folder.mkdir(parents=True,exist_ok=True)
    for old in folder.glob("sinan-*.zip.part"):
        try:
            if time.time()-old.stat().st_mtime>86400: old.unlink(missing_ok=True)
        except OSError: pass

    def archive_date(headers):
        raw=headers.get("Last-Modified")
        if raw:
            try: return parsedate_to_datetime(raw).date().isoformat()
            except (TypeError,ValueError,OverflowError): pass
        return date.today().isoformat()

    expected_size=0
    fd,temp_name=tempfile.mkstemp(prefix="sinan-",suffix=".zip.part",dir=str(folder))
    os.close(fd)
    temp_path=Path(temp_name)
    try:
        request=urllib.request.Request(url,headers={"User-Agent":"TabulaSUS/1.0","Accept":"application/zip"})
        downloaded=0
        with open_verified_https(request,SINAN_DENGUE_ARCHIVE_HOST,120) as response, temp_path.open("wb") as output:
            expected_size=int(response.headers.get("Content-Length") or 0)
            updated_at=archive_date(response.headers)
            if expected_size>SINAN_DENGUE_ARCHIVE_MAX_BYTES: raise ValueError(f"O arquivo anual do {source_name} ultrapassa o limite seguro de download.")
            if shutil.disk_usage(folder).free<(expected_size or 32*1024*1024)+16*1024*1024:
                raise ValueError(f"Não há espaço livre suficiente para baixar o arquivo anual do {source_name}.")
            while True:
                chunk=response.read(1024*1024)
                if not chunk: break
                downloaded+=len(chunk)
                if downloaded>SINAN_DENGUE_ARCHIVE_MAX_BYTES or (expected_size and downloaded>expected_size):
                    raise ValueError(f"O arquivo anual do {source_name} ultrapassou o tamanho informado pelo servidor.")
                output.write(chunk)
                if progress:
                    percent=10+int(20*downloaded/expected_size) if expected_size else 10
                    size_label=f"{downloaded/1024/1024:.1f} MB"+(f" de {expected_size/1024/1024:.1f} MB" if expected_size else "")
                    progress(min(30,percent),f"Baixando arquivo anual do {source_name} · {size_label}")
        if expected_size and downloaded!=expected_size: raise ValueError(f"O download do {source_name} terminou antes de o arquivo ser recebido por completo.")
        with zipfile.ZipFile(temp_path) as bundle:
            if len(bundle.infolist())>1000: raise ValueError(f"O pacote oficial do {source_name} contém itens demais.")
            members=[entry for entry in bundle.infolist() if not entry.is_dir() and entry.filename.replace("\\","/").rsplit("/",1)[-1].casefold()==member_name.casefold()]
            if len(members)!=1 or not 0<members[0].file_size<=SINAN_DENGUE_CSV_MAX_BYTES:
                raise ValueError(f"O pacote oficial do {source_name} está incompleto ou não contém o CSV esperado para este ano.")
        return temp_path,updated_at
    except urllib.error.HTTPError as exc:
        temp_path.unlink(missing_ok=True)
        if exc.code==404: raise ValueError(f"O arquivo anual oficial de {config['label'] if config else 'mortalidade'} do {source_name} ainda não está disponível para {year}.") from exc
        raise ValueError(f"O servidor oficial do {source_name} respondeu com erro HTTP {exc.code}.") from exc
    except (OSError,TimeoutError,urllib.error.URLError) as exc:
        temp_path.unlink(missing_ok=True)
        raise ValueError(f"Não foi possível baixar o arquivo anual oficial do {source_name}. {exc}") from exc
    except Exception:
        temp_path.unlink(missing_ok=True)
        raise

def _sinan_json_request(url: str, host: str, timeout: int=35, max_bytes: int=16*1024*1024):
    request=urllib.request.Request(url,headers={"User-Agent":"TabulaSUS/1.0","Accept":"application/json"})
    with open_verified_https(request,host,timeout) as response:
        body=response.read(max_bytes+1)
        if len(body)>max_bytes: raise ValueError("A fonte oficial retornou uma resposta maior que o limite seguro.")
        encoding=str(response.headers.get("Content-Encoding") or "").strip().lower()
    if "gzip" in encoding:
        try:
            with gzip.GzipFile(fileobj=io.BytesIO(body)) as compressed:
                body=compressed.read(max_bytes+1)
            if len(body)>max_bytes: raise ValueError("A fonte oficial retornou uma resposta descompactada maior que o limite seguro.")
        except (OSError,EOFError) as exc: raise ValueError("A fonte oficial retornou um pacote gzip inválido.") from exc
    elif encoding and encoding not in {"identity"}:
        raise ValueError("A fonte oficial retornou uma compactação não reconhecida.")
    try: return json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError,ValueError) as exc: raise ValueError("A fonte oficial respondeu em um formato inesperado.") from exc

def _sinan_ibge_municipalities():
    target=cache_target("sinan_ibge_municipalities",{"version":2})
    cached=cache_read(target)
    names={}
    local_folder=UPLOADS/".cache"/"municipalities"
    local_paths=local_folder.glob("*.json") if local_folder.is_dir() else ()
    for local_path in local_paths:
        local=cache_read(local_path)
        options=local.get("municipalities") if isinstance(local,dict) else None
        if not isinstance(options,list): continue
        for item in options:
            if not isinstance(item,dict): continue
            raw_code=str(item.get("code") or item.get("ibge_id") or "")
            code=re.sub(r"\D","",raw_code)
            name=_report_label(item.get("name") or "")
            if len(code)==7: code=code[:6]
            if len(code)==6 and name: names[code]=name
    if isinstance(cached,dict) and isinstance(cached.get("municipalities"),dict):
        names.update({str(code):_report_label(name) for code,name in cached["municipalities"].items() if re.fullmatch(r"\d{6}",str(code)) and _report_label(name)})
        if time.time()-float(cached.get("fetched_at",0))<30*86400:
            return names
    if len(names)>=5000:
        return names
    url="https://servicodados.ibge.gov.br/api/v1/localidades/municipios?orderBy=nome"
    try:
        data=_sinan_json_request(url,"servicodados.ibge.gov.br",timeout=25,max_bytes=16*1024*1024)
    except Exception:
        if names: return names
        raise
    if not isinstance(data,list):
        if names: return names
        raise ValueError("O IBGE não retornou a lista de municípios esperada.")
    ibge_names={}
    for item in data:
        if not isinstance(item,dict): continue
        code=str(item.get("id") or "")
        name=_report_label(item.get("nome") or "")
        if len(code)==7 and code[:6].isdigit() and name: ibge_names[code[:6]]=name
    names.update(ibge_names)
    if not names: raise ValueError("O IBGE não retornou nomes de municípios válidos.")
    cache_write(target,{"fetched_at":time.time(),"municipalities":names},max_bytes=8_000_000,keep=4)
    return names

def _sinan_dengue_source_rows(year: int, municipality: str, report_id: str="sinan-dengue", progress=None):
    config=SINAN_AGRAVOS[report_id]
    identity={"version":8,"year":year,"notifyingMunicipality":municipality} if report_id=="sinan-dengue" else {"version":11,"report":report_id,"year":year,"notifyingMunicipality":municipality}
    target=cache_target("sinan_dengue",identity)
    with interprocess_lock(target.with_suffix(".lock")):
        cached=cache_read(target)
        cache_lifetime=24*3600 if year==date.today().year else 30*86400
        if isinstance(cached,dict) and isinstance(cached.get("rows"),list) and isinstance(cached.get("units"),list) and isinstance(cached.get("details"),list) and time.time()-float(cached.get("fetched_at",0))<cache_lifetime:
            if progress: progress(90,"Usando os totais agregados do SINAN em cache local")
            return cached["rows"],cached["units"],cached["details"],"totais agregados em cache local",cached.get("updatedAt"),int(cached.get("invalidOnset",0)),bool(cached.get("hasUnitField"))
        aggregates={}; unit_aggregates={}; detail_aggregates={}; invalid_onset=0; matched=0; scanned=0; maximum=500_000; has_unit_field=False
        expected_member=f"{config['prefix']}BR{year % 100:02d}.csv"
        archive,updated_at=_sinan_dengue_archive(year,report_id,progress)
        try:
            with zipfile.ZipFile(archive) as bundle:
                entries=[entry for entry in bundle.infolist() if not entry.is_dir() and entry.filename.replace("\\","/").rsplit("/",1)[-1].casefold()==expected_member.casefold()]
                if len(entries)!=1 or entries[0].file_size>SINAN_DENGUE_CSV_MAX_BYTES:
                    raise ValueError("O CSV anual do SINAN não corresponde ao ano selecionado ou excede o limite de leitura.")
                info=entries[0]
                with bundle.open(info) as binary, io.TextIOWrapper(binary,encoding="latin1",newline="") as text_stream:
                    reader=csv.reader(text_stream,delimiter=",")
                    header=next(reader,[])
                    headers={str(name or "").lstrip("\ufeff").strip().upper():index for index,name in enumerate(header)}
                    required=("ID_AGRAVO","NU_ANO","ID_MUNICIP","DT_SIN_PRI","SEM_PRI","ID_MN_RESI","CLASSI_FIN","CRITERIO","EVOLUCAO")
                    missing=[name for name in required if name not in headers]
                    if missing: raise ValueError("O CSV oficial do SINAN não contém os campos esperados: "+", ".join(missing)+".")
                    has_unit_field="ID_UNIDADE" in headers
                    max_required_index=max(headers[name] for name in required)
                    if max_required_index>=len(header): raise ValueError("O cabeçalho do CSV oficial do SINAN está incompleto.")
                    if progress: progress(32,f"Lendo registros do arquivo oficial do SINAN · {year}")
                    for item in reader:
                        scanned+=1
                        if progress and scanned%25000==0:
                            read_bytes=min(info.file_size,binary.tell())
                            percent=32+int(54*read_bytes/max(1,info.file_size))
                            progress(min(86,percent),f"Analisando SINAN · {read_bytes/1024/1024:.0f} de {info.file_size/1024/1024:.0f} MB · {scanned:,} registros".replace(",","."))
                        if len(item)<=max_required_index: continue
                        if str(item[headers["NU_ANO"]] or "").strip()!=str(year): continue
                        if re.sub(r"\D","",str(item[headers["ID_MUNICIP"]] or ""))!=municipality: continue
                        if re.sub(r"[^a-z0-9]","",_sinan_code(item[headers["ID_AGRAVO"]]))!=config["icd"]: continue
                        onset=str(item[headers["DT_SIN_PRI"]] or "").strip()
                        parsed=re.match(r"^(\d{4})-(\d{2})-(\d{2})",onset)
                        if parsed: onset_year,onset_month,onset_day=int(parsed.group(1)),int(parsed.group(2)),int(parsed.group(3))
                        else:
                            parsed=re.match(r"^(\d{2})/(\d{2})/(\d{4})$",onset)
                            if parsed: onset_year,onset_month,onset_day=int(parsed.group(3)),int(parsed.group(2)),int(parsed.group(1))
                            else:
                                compact=re.match(r"^(\d{4})(\d{2})(\d{2})$",onset)
                                if compact: onset_year,onset_month,onset_day=int(compact.group(1)),int(compact.group(2)),int(compact.group(3))
                                else: invalid_onset+=1; continue
                        try: date(onset_year,onset_month,onset_day)
                        except ValueError: invalid_onset+=1; continue
                        if onset_year!=year: continue
                        raw_week=re.sub(r"\D","",str(item[headers["SEM_PRI"]] or ""))
                        week=int(raw_week[-2:]) if len(raw_week)>=2 else 0
                        if not 1<=week<=53: invalid_onset+=1; continue
                        matched+=1
                        if matched>maximum: raise ValueError("Este município ultrapassa 500 mil notificações no ano selecionado; o recorte foi interrompido para proteger o desempenho.")
                        residence=re.sub(r"\D", "", _sinan_code(item[headers["ID_MN_RESI"]]))
                        if len(residence)!=6 or residence=="000000": residence=""
                        code=residence or "000000"
                        metrics={"notifications":0,"probable":0,"confirmed":0,"severe":0,"dengueDeaths":0,"discarded":0,"hospitalizations":0,"pregnant":0,"diseaseDeaths":0,"pending":0}
                        row=aggregates.setdefault((onset_month,code),{"month":onset_month,"residenceCode":residence,**metrics})
                        unit_index=headers.get("ID_UNIDADE")
                        unit_value=item[unit_index] if unit_index is not None and unit_index<len(item) else ""
                        unit_code=re.sub(r"\D","",_sinan_code(unit_value))
                        unit_code=unit_code.zfill(7) if 0<len(unit_code)<=7 else ""
                        if unit_code=="0000000": unit_code=""
                        unit_row=unit_aggregates.setdefault((onset_month,week,unit_code),{"month":onset_month,"week":week,"unitCode":unit_code,**metrics})
                        detail_row=detail_aggregates.setdefault((onset_month,week,unit_code,code),{"month":onset_month,"week":week,"unitCode":unit_code,"residenceCode":residence,**metrics})
                        classification=_sinan_code(item[headers["CLASSI_FIN"]]); criterion=_sinan_code(item[headers["CRITERIO"]]); evolution=_sinan_code(item[headers["EVOLUCAO"]])
                        confirmed=(classification in {"1","2","3","4","10","11","12"} and criterion in {"1","2"}) if report_id=="sinan-dengue" else classification==("13" if report_id=="sinan-chikungunya" else "1")
                        discarded=classification==("2" if report_id=="sinan-zika" else "5")
                        pending=classification in {"","0","8","9"}
                        hospital_index=headers.get("HOSPITALIZ")
                        hospitalized=report_id=="sinan-chikungunya" and hospital_index is not None and hospital_index<len(item) and _sinan_code(item[hospital_index])=="1"
                        pregnant_index=headers.get("CS_GESTANT")
                        pregnant=report_id=="sinan-zika" and pregnant_index is not None and pregnant_index<len(item) and _sinan_code(item[pregnant_index]) in {"1","2","3","4"}
                        for group in (row,unit_row,detail_row):
                            group["notifications"]+=1
                            if not discarded: group["probable"]+=1
                            if confirmed: group["confirmed"]+=1
                            if discarded: group["discarded"]+=1
                            if report_id=="sinan-dengue":
                                if confirmed and classification in {"2","3","4","11","12"}: group["severe"]+=1
                                if confirmed and evolution=="2": group["dengueDeaths"]+=1
                            else:
                                if pending: group["pending"]+=1
                                if hospitalized: group["hospitalizations"]+=1
                                if pregnant: group["pregnant"]+=1
                                if confirmed and evolution=="2": group["diseaseDeaths"]+=1
        except (csv.Error,UnicodeError,zipfile.BadZipFile,EOFError) as exc:
            raise ValueError("Não foi possível ler o CSV do pacote oficial do SINAN; tente novamente para baixar uma cópia íntegra.") from exc
        finally:
            archive.unlink(missing_ok=True)
        fetched_at=time.time()
        grouped_rows=list(aggregates.values())
        grouped_units=list(unit_aggregates.values())
        grouped_details=list(detail_aggregates.values())
        cache_write(target,{"fetched_at":fetched_at,"updatedAt":updated_at,"invalidOnset":invalid_onset,"hasUnitField":has_unit_field,"rows":grouped_rows,"units":grouped_units,"details":grouped_details,"sourceMode":"CSV oficial"},max_bytes=64_000_000,keep=20)
        return grouped_rows,grouped_units,grouped_details,"CSV oficial",updated_at,invalid_onset,has_unit_field

SIM_CID_CHAPTERS=(("A00","B99","Infecciosas e parasitárias"),("C00","D48","Neoplasias"),("D50","D89","Doenças do sangue"),("E00","E90","Endócrinas e metabólicas"),("F00","F99","Transtornos mentais"),("G00","G99","Sistema nervoso"),("H00","H59","Olhos"),("H60","H95","Ouvidos"),("I00","I99","Aparelho circulatório"),("J00","J99","Aparelho respiratório"),("K00","K93","Aparelho digestivo"),("L00","L99","Pele"),("M00","M99","Sistema osteomuscular"),("N00","N99","Aparelho geniturinário"),("O00","O99","Gravidez, parto e puerpério"),("P00","P96","Condições perinatais"),("Q00","Q99","Malformações congênitas"),("R00","R99","Sinais e causas mal definidas"),("S00","T98","Lesões e envenenamentos"),("V01","Y98","Causas externas"),("Z00","Z99","Fatores de saúde"),("U00","U99","Códigos especiais"))

SINASC_METRIC_KEYS=("births","vaginal","cesarean","deliveryKnown","prenatal7","prenatal0to3","prenatalKnown","earlyPrenatal","premature","gestationKnown","lowWeight","weightKnown","teenMothers","mothers35","lowApgar5","apgarKnown","anomalies","localResidence","outsideResidence","unknownResidence")

def _sinasc_archive_download(year: int, progress=None):
    """Fetch one fixed annual CSV package from the official SINASC open-data host."""
    folder=UPLOADS/".cache"/"sinasc-source"
    folder.mkdir(parents=True,exist_ok=True)
    for old in folder.glob("sinasc-*.part"):
        try:
            if time.time()-old.stat().st_mtime>86400: old.unlink(missing_ok=True)
        except OSError: pass
    expected_member=f"SINASC_{year}.csv"
    def valid_archive(path):
        try:
            with zipfile.ZipFile(path) as bundle:
                entries=bundle.infolist()
                matches=[item for item in entries if not item.is_dir() and item.filename.replace("\\","/").rsplit("/",1)[-1].casefold()==expected_member.casefold()]
                return len(entries)<=10 and len(matches)==1 and 0<matches[0].file_size<=2*1024*1024*1024
        except (OSError,zipfile.BadZipFile,ValueError): return False
    url=f"https://{SINAN_DENGUE_ARCHIVE_HOST}/ckan.saude.gov.br/SINASC/csv/SINASC_{year}_csv.zip"
    request=urllib.request.Request(url,headers={"User-Agent":"TabulaSUS/1.0","Accept":"application/zip"})
    fd,name=tempfile.mkstemp(prefix="sinasc-",suffix=".part",dir=str(folder)); os.close(fd)
    temp=Path(name)
    try:
        with open_verified_https(request,SINAN_DENGUE_ARCHIVE_HOST,120) as response, temp.open("wb") as output:
            size=int(response.headers.get("Content-Length") or 0)
            modified=response.headers.get("Last-Modified")
            try: updated_at=parsedate_to_datetime(modified).date().isoformat() if modified else date.today().isoformat()
            except (TypeError,ValueError,OverflowError): updated_at=date.today().isoformat()
            if size>256*1024*1024: raise ValueError("O arquivo anual do SINASC ultrapassa o limite seguro de download.")
            if shutil.disk_usage(folder).free<(size or 128*1024*1024)+32*1024*1024: raise ValueError("Espaço insuficiente para baixar o SINASC.")
            received=0
            while True:
                chunk=response.read(1024*1024)
                if not chunk: break
                received+=len(chunk)
                if received>256*1024*1024 or (size and received>size): raise ValueError("O download do SINASC excedeu o tamanho esperado.")
                output.write(chunk)
                if progress: progress(min(35,5+int(30*received/max(size,received))),f"Baixando SINASC {year} · {received/1048576:.1f} MB"+(f" de {size/1048576:.1f} MB" if size else ""))
        if size and received!=size: raise ValueError("O download do SINASC terminou incompleto.")
        if not valid_archive(temp): raise ValueError("O pacote oficial do SINASC não contém o CSV esperado.")
        result=temp
        temp=None
        return result,updated_at
    except urllib.error.HTTPError as exc:
        if exc.code==404: raise ValueError(f"O arquivo oficial do SINASC de {year} ainda não foi publicado.") from exc
        raise ValueError(f"O servidor oficial do SINASC respondeu com HTTP {exc.code}.") from exc
    except (OSError,TimeoutError,urllib.error.URLError) as exc:
        raise ValueError(f"Não foi possível baixar o arquivo oficial do SINASC: {exc}") from exc
    finally:
        if temp is not None: temp.unlink(missing_ok=True)

def _sinasc_archive(year: int, progress=None):
    folder=UPLOADS/".cache"/"sinasc-source"
    folder.mkdir(parents=True,exist_ok=True)
    archive=folder/f"SINASC_{year}_csv.zip"
    metadata=folder/f"SINASC_{year}_csv.json"
    lifetime=24*3600 if year==date.today().year else 30*86400
    with interprocess_lock(archive.with_suffix(".lock")):
        stored=cache_read(metadata)
        if archive.is_file() and zipfile.is_zipfile(archive) and time.time()-float((stored or {}).get("fetched_at",archive.stat().st_mtime))<lifetime:
            if progress: progress(35,f"Usando o pacote oficial do SINASC {year} salvo neste computador")
            return archive,str((stored or {}).get("updatedAt") or date.fromtimestamp(archive.stat().st_mtime).isoformat())
        try: downloaded,updated_at=_sinasc_archive_download(year,progress)
        except (OSError,ValueError,TimeoutError):
            if not archive.is_file() or not zipfile.is_zipfile(archive): raise
            if progress: progress(35,f"Usando a última cópia disponível do SINASC {year}")
            return archive,str((stored or {}).get("updatedAt") or date.fromtimestamp(archive.stat().st_mtime).isoformat())
        try:
            os.replace(downloaded,archive)
        except OSError:
            if not archive.is_file() or not zipfile.is_zipfile(archive): raise
            downloaded.unlink(missing_ok=True)
            return archive,str((stored or {}).get("updatedAt") or date.fromtimestamp(archive.stat().st_mtime).isoformat())
        cache_write(metadata,{"fetched_at":time.time(),"updatedAt":updated_at},max_bytes=10_000,keep=2)
        return archive,updated_at

def _sinasc_source(year: int, uf: str, progress=None):
    target=cache_target("sinasc_maternity",{"version":5,"year":year,"uf":uf})
    detail_target=target.with_suffix(".sqlite3")
    with interprocess_lock(target.with_suffix(".lock")):
        cached=cache_read(target)
        lifetime=24*3600 if year==date.today().year else 30*86400
        if isinstance(cached,dict) and isinstance(cached.get("groups"),list) and detail_target.is_file() and time.time()-float(cached.get("fetched_at",0))<lifetime:
            if progress: progress(92,"Usando o resumo anual do SINASC salvo neste computador")
            return cached
        archive,updated_at=_sinasc_archive(year,progress)
        groups={}; scanned=0; included=0; unassigned=0
        detail_fd,detail_name=tempfile.mkstemp(prefix="sinasc-detail-",suffix=".sqlite3",dir=str(target.parent)); os.close(detail_fd)
        detail_temp=Path(detail_name)
        detail_db=None
        try:
            detail_db=sqlite3.connect(str(detail_temp))
            detail_db.execute("CREATE TABLE births (month INTEGER, occurrence TEXT, cnes TEXT, birth_date TEXT, residence TEXT, sex TEXT, maternal_age TEXT, delivery TEXT, prenatal TEXT, prenatal_start TEXT, gestation TEXT, weight TEXT, apgar1 TEXT, apgar5 TEXT, anomaly TEXT, anomaly_code TEXT, education TEXT, race TEXT, pregnancy TEXT, metrics TEXT)")
            with zipfile.ZipFile(archive) as bundle:
                member=next(item for item in bundle.infolist() if item.filename.replace("\\","/").rsplit("/",1)[-1].casefold()==f"SINASC_{year}.csv".casefold())
                with bundle.open(member) as binary, io.TextIOWrapper(binary,encoding="latin1",newline="") as stream:
                    reader=csv.reader(stream,delimiter=";")
                    fields={name.lstrip("\ufeff").strip().upper():index for index,name in enumerate(next(reader))}
                    required={"CODESTAB","CODMUNNASC","CODMUNRES","DTNASC","LOCNASC","PARTO","PESO","IDADEMAE"}
                    if not required.issubset(fields): raise ValueError("O CSV oficial do SINASC não contém os campos essenciais do relatório.")
                    def field(row,key):
                        pos=fields.get(key)
                        return row[pos].strip() if pos is not None and pos<len(row) else ""
                    for row in reader:
                        scanned+=1
                        if progress and scanned%100000==0: progress(min(89,36+int(52*binary.tell()/max(1,member.file_size))),f"Lendo SINASC {year} · {scanned:,} registros".replace(",","."))
                        occurrence=re.sub(r"\D","",field(row,"CODMUNNASC"))[:6]
                        if not re.fullmatch(r"\d{6}",occurrence) or occurrence[:2]!=PREDEFINED_UF_CODES[uf]: continue
                        if field(row,"LOCNASC") not in {"1","2"}: continue
                        raw_date=field(row,"DTNASC")
                        if not re.fullmatch(r"\d{8}",raw_date): continue
                        try: birth_date=date(int(raw_date[4:]),int(raw_date[2:4]),int(raw_date[:2]))
                        except ValueError: continue
                        if birth_date.year!=year: continue
                        code=re.sub(r"\D","",field(row,"CODESTAB"))
                        if not re.fullmatch(r"\d{7}",code): code="0000000"; unassigned+=1
                        key=(birth_date.month,occurrence,code)
                        item=groups.setdefault(key,{"month":birth_date.month,"occurrenceCode":occurrence,"cnes":code,**{metric:0 for metric in SINASC_METRIC_KEYS}})
                        previous={metric:item[metric] for metric in SINASC_METRIC_KEYS}
                        item["births"]+=1; included+=1
                        delivery=field(row,"PARTO")
                        if delivery in {"1","2"}:
                            item["deliveryKnown"]+=1; item["vaginal" if delivery=="1" else "cesarean"]+=1
                        prenatal=field(row,"CONSPRENAT")
                        count=int(prenatal) if re.fullmatch(r"\d{1,2}",prenatal) and int(prenatal)<=60 else None
                        category=field(row,"CONSULTAS")
                        if count is not None:
                            item["prenatalKnown"]+=1
                            if count>=7: item["prenatal7"]+=1
                            if count<=3: item["prenatal0to3"]+=1
                        elif category in {"1","2","3","4"}:
                            item["prenatalKnown"]+=1
                            if category=="4": item["prenatal7"]+=1
                            if category in {"1","2"}: item["prenatal0to3"]+=1
                        prenatal_month=field(row,"MESPRENAT")
                        if re.fullmatch(r"\d{1,2}",prenatal_month) and 1<=int(prenatal_month)<=3: item["earlyPrenatal"]+=1
                        weeks=field(row,"SEMAGESTAC")
                        gestation=int(weeks) if re.fullmatch(r"\d{1,2}",weeks) and 18<=int(weeks)<=45 else None
                        if gestation is not None:
                            item["gestationKnown"]+=1
                            if gestation<37: item["premature"]+=1
                        elif field(row,"GESTACAO") in {"1","2","3","4","5","6"}:
                            item["gestationKnown"]+=1
                            if field(row,"GESTACAO") in {"1","2","3","4"}: item["premature"]+=1
                        weight=field(row,"PESO")
                        if re.fullmatch(r"\d{3,4}",weight) and 100<=int(weight)<=8000:
                            item["weightKnown"]+=1
                            if int(weight)<2500: item["lowWeight"]+=1
                        age=field(row,"IDADEMAE")
                        if re.fullmatch(r"\d{1,2}",age):
                            age_value=int(age)
                            if 10<=age_value<20: item["teenMothers"]+=1
                            if 35<=age_value<=60: item["mothers35"]+=1
                        apgar=field(row,"APGAR5")
                        if re.fullmatch(r"\d{1,2}",apgar) and int(apgar)<=10:
                            item["apgarKnown"]+=1
                            if int(apgar)<7: item["lowApgar5"]+=1
                        if field(row,"IDANOMAL")=="1": item["anomalies"]+=1
                        residence=re.sub(r"\D","",field(row,"CODMUNRES"))[:6]
                        residence_known=bool(re.fullmatch(r"\d{6}",residence) and residence[:2] in PREDEFINED_UF_CODES.values())
                        item["localResidence" if residence==occurrence else "outsideResidence" if residence_known else "unknownResidence"]+=1
                        metrics=json.dumps({metric:item[metric]-previous[metric] for metric in SINASC_METRIC_KEYS if item[metric]!=previous[metric]},separators=(",",":"))
                        detail_db.execute("INSERT INTO births VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",(birth_date.month,occurrence,code,birth_date.isoformat(),residence,field(row,"SEXO"),field(row,"IDADEMAE"),delivery,prenatal if count is not None else f"faixa:{category}",prenatal_month,weeks if gestation is not None else f"faixa:{field(row,'GESTACAO')}",weight,field(row,"APGAR1"),field(row,"APGAR5"),field(row,"IDANOMAL"),field(row,"CODANOMAL")[:40],field(row,"ESCMAE2010"),field(row,"RACACORMAE"),field(row,"GRAVIDEZ"),metrics))
            detail_db.execute("CREATE INDEX births_scope ON births(month,occurrence,cnes)")
            detail_db.commit(); detail_db.close(); detail_db=None
            os.replace(detail_temp,detail_target)
        finally:
            if detail_db is not None: detail_db.close()
            if detail_temp.exists(): detail_temp.unlink(missing_ok=True)
        data={"fetched_at":time.time(),"updatedAt":updated_at,"groups":list(groups.values()),"scanned":scanned,"included":included,"unassigned":unassigned}
        cache_write(target,data,max_bytes=100_000_000,keep=8)
        return data

SINASC_FILTER_VALUES={
    "residenceOrigin":{"local","outside","unknown"},
    "delivery":{"1","2","unknown"},
    "prenatalBand":{"0","1-3","4-6","7+","unknown"},
    "prenatalStart":{"1-3","4-6","7-9","unknown"},
    "gestation":{"under22","22-27","28-31","32-36","37-41","42+","unknown"},
    "weight":{"under1500","1500-2499","2500+","unknown"},
    "maternalAge":{"under20","20-34","35+","unknown"},
    "maternalEducation":{"0","1","2","3","4","5","unknown"},
    "maternalRace":{"1","2","3","4","5","unknown"},
    "apgar1":{"0-3","4-6","7-10","unknown"},
    "apgar5":{"0-3","4-6","7-10","unknown"},
    "anomaly":{"1","2","unknown"}
}

def _sinasc_selected_filters(payload):
    submitted=payload.get("sinascFilters") or {}
    if isinstance(submitted,dict) and "cnesManagement" in submitted and "cnesManagementCode" not in submitted:
        submitted={**submitted,"cnesManagementCode":submitted.get("cnesManagement")}
        submitted.pop("cnesManagement",None)
    if not isinstance(submitted,dict) or set(submitted)-set(SINASC_FILTER_VALUES)-{"residenceMunicipality","cnesManagementCode"}:
        raise ValueError("Os filtros do SINASC são inválidos.")
    selected={}
    for key,values in submitted.items():
        if not isinstance(values,list) or len(values)>30 or any(not isinstance(value,str) for value in values):
            raise ValueError("Os filtros do SINASC são inválidos.")
        allowed={"MUNICIPAL","ESTADUAL","DUPLA","NAO_INFORMADA"} if key=="cnesManagementCode" else SINASC_FILTER_VALUES.get(key)
        distinct=sorted(set(values))
        if any(not (re.fullmatch(r"\d{6}",value) if key=="residenceMunicipality" else value in allowed) for value in distinct):
            raise ValueError("Uma categoria selecionada não existe no SINASC.")
        if distinct: selected[key]=set(distinct)
    return selected

def _sinasc_birth_categories(birth):
    def number(key,minimum,maximum):
        value=str(birth[key] or "")
        return int(value) if value.isdigit() and minimum<=int(value)<=maximum else None
    residence=str(birth["residence"] or "")
    occurrence=str(birth["occurrence"] or "")
    prenatal=str(birth["prenatal"] or "")
    if prenatal.startswith("faixa:"):
        prenatal_band={"1":"0","2":"1-3","3":"4-6","4":"7+"}.get(prenatal[6:],"unknown")
    else:
        count=number("prenatal",0,60)
        prenatal_band="unknown" if count is None else "0" if count==0 else "1-3" if count<=3 else "4-6" if count<=6 else "7+"
    start=number("prenatal_start",1,9)
    gestation=str(birth["gestation"] or "")
    if gestation.startswith("faixa:"):
        gestation_band={"1":"under22","2":"22-27","3":"28-31","4":"32-36","5":"37-41","6":"42+"}.get(gestation[6:],"unknown")
    else:
        weeks=number("gestation",18,45)
        gestation_band="unknown" if weeks is None else "under22" if weeks<22 else "22-27" if weeks<28 else "28-31" if weeks<32 else "32-36" if weeks<37 else "37-41" if weeks<42 else "42+"
    weight=number("weight",100,8000)
    age=number("maternal_age",10,60)
    def apgar_band(key):
        value=number(key,0,10)
        return "unknown" if value is None else "0-3" if value<=3 else "4-6" if value<=6 else "7-10"
    return {
        "residenceOrigin":"local" if residence==occurrence else "outside" if re.fullmatch(r"\d{6}",residence) and residence[:2] in PREDEFINED_UF_CODES.values() else "unknown",
        "residenceMunicipality":residence,
        "delivery":birth["delivery"] if birth["delivery"] in {"1","2"} else "unknown",
        "prenatalBand":prenatal_band,
        "prenatalStart":"unknown" if start is None else "1-3" if start<=3 else "4-6" if start<=6 else "7-9",
        "gestation":gestation_band,
        "weight":"unknown" if weight is None else "under1500" if weight<1500 else "1500-2499" if weight<2500 else "2500+",
        "maternalAge":"unknown" if age is None else "under20" if age<20 else "20-34" if age<35 else "35+",
        "maternalEducation":birth["education"] if birth["education"] in {"0","1","2","3","4","5"} else "unknown",
        "maternalRace":birth["race"] if birth["race"] in {"1","2","3","4","5"} else "unknown",
        "apgar1":apgar_band("apgar1"),"apgar5":apgar_band("apgar5"),
        "anomaly":birth["anomaly"] if birth["anomaly"] in {"1","2"} else "unknown"
    }

def _sinasc_matches_filters(birth,selected):
    if not selected: return True
    categories=_sinasc_birth_categories(birth)
    return all(key=="cnesManagementCode" or categories[key] in values for key,values in selected.items())

def _sinasc_maternity_names(codes: list[str], include_neighborhood: bool=False, include_management: bool=False):
    valid=sorted({code for code in codes if re.fullmatch(r"\d{7}",code) and code!="0000000"})
    if not valid:
        if include_neighborhood and include_management: return {},0,{},{},{}
        if include_management: return {},0,{},{}
        if include_neighborhood: return {},0,{}
        return {},0
    target=cache_target("sinasc_maternity_names",{"version":1})
    now=time.time(); names={}; neighborhoods={}; management={}; management_updated={}; missing=[]; failed=0
    with interprocess_lock(target.with_suffix(".lock")):
        cached=cache_read(target)
        entries=cached.get("names",{}) if isinstance(cached,dict) and isinstance(cached.get("names"),dict) else {}
        for code in valid:
            entry=entries.get(code,{})
            fresh=now-float(entry.get("checkedAt",0))<(30*86400 if entry.get("name") else 86400)
            neighborhood_checked=bool(entry.get("neighborhoodChecked"))
            management_checked=bool(entry.get("managementChecked")) and now-float(entry.get("managementCheckedAt",0))<7*86400
            if fresh and (not include_neighborhood or neighborhood_checked) and (not include_management or management_checked):
                names[code]=entry.get("name") or ""
                neighborhoods[code]=entry.get("neighborhood") or ""
                management[code]=entry.get("management") or "NAO_INFORMADA"
                management_updated[code]=entry.get("managementUpdatedAt") or ""
            else: missing.append(code)
        def lookup(code):
            data,ok=_cnes_open_data_json(f"/cnes/estabelecimentos/{code}")
            if not ok: return code,"","","NAO_INFORMADA","",False
            if not isinstance(data,dict): return code,"","","NAO_INFORMADA","",False
            returned=re.sub(r"\D","",str(data.get("codigo_cnes") or data.get("co_cnes") or "")).zfill(7)
            if returned!=code: return code,"","","NAO_INFORMADA","",False
            name=_report_label(data.get("nome_fantasia") or data.get("nome_razao_social") or "")[:180]
            neighborhood=_report_label(data.get("bairro_estabelecimento") or "")[:120]
            manager=_normalize_cnes_management(data.get("tipo_gestao"))
            updated=_report_label(data.get("data_atualizacao") or "")[:20]
            return code,name,neighborhood,manager,updated,True
        if missing:
            with ThreadPoolExecutor(max_workers=min(8,len(missing)),thread_name_prefix="sinasc-cnes") as executor:
                for future in as_completed([executor.submit(lookup,code) for code in missing]):
                    try: code,name,neighborhood,manager,updated,ok=future.result()
                    except Exception: failed+=1; continue
                    if not ok: failed+=1; continue
                    previous=entries.get(code,{})
                    entries[code]={**previous,"name":name or previous.get("name") or "","neighborhood":neighborhood or previous.get("neighborhood") or "",
                        "management":manager,"managementChecked":True,"managementCheckedAt":now,"managementUpdatedAt":updated,
                        "neighborhoodChecked":True,"checkedAt":now}
                    names[code]=name; neighborhoods[code]=neighborhood
                    management[code]=manager; management_updated[code]=updated
            cache_write(target,{"names":entries},max_bytes=2_000_000,keep=2)
    if include_neighborhood and include_management: return names,failed,neighborhoods,management,management_updated
    if include_neighborhood: return names,failed,neighborhoods
    if include_management: return names,failed,management,management_updated
    return names,failed

def predefined_sinasc_maternity(payload: dict[str,Any], progress=None):
    year=payload.get("year"); month=payload.get("month"); uf=str(payload.get("uf") or "").upper(); municipality=str(payload.get("municipalityCode") or "")
    if not isinstance(year,int) or not 2010<=year<=date.today().year or not isinstance(month,int) or not 1<=month<=12: raise ValueError("Selecione um período válido para o SINASC, a partir de 2010.")
    if uf not in PREDEFINED_UF_CODES or not re.fullmatch(r"\d{6}",municipality) or municipality[:2]!=PREDEFINED_UF_CODES[uf]: raise ValueError("Selecione o município onde ocorreram os nascimentos.")
    if str(payload.get("view") or "full")!="full": raise ValueError("Selecione uma visão válida do relatório do SINASC.")
    selected_filters=_sinasc_selected_filters(payload)
    data=_sinasc_source(year,uf,progress)
    if selected_filters:
        filtered={}
        detail_target=cache_target("sinasc_maternity",{"version":5,"year":year,"uf":uf}).with_suffix(".sqlite3")
        with sqlite3.connect(str(detail_target)) as db:
            db.row_factory=sqlite3.Row
            for birth in db.execute("SELECT * FROM births WHERE month=? AND occurrence=?",(month,municipality)):
                if not _sinasc_matches_filters(birth,selected_filters): continue
                code=birth["cnes"]
                item=filtered.setdefault(code,{"month":month,"occurrenceCode":municipality,"cnes":code,**{metric:0 for metric in SINASC_METRIC_KEYS}})
                for metric,increment in json.loads(birth["metrics"]).items(): item[metric]+=increment
        selected=list(filtered.values())
    else:
        selected=[dict(row) for row in data["groups"] if row["month"]==month and row["occurrenceCode"]==municipality]
    if progress: progress(93,"Identificando os estabelecimentos no CNES")
    management_selected=selected_filters.get("cnesManagementCode",set())
    if management_selected:
        names,lookup_failures,management_by_cnes,management_updated=_sinasc_maternity_names([row["cnes"] for row in selected],include_management=True)
        if lookup_failures:
            raise RuntimeError("Não foi possível consultar a gestão atual no CNES para todas as maternidades. Tente novamente quando o cadastro estiver disponível.")
        selected=[row for row in selected if management_by_cnes.get(row["cnes"]) in management_selected]
    else:
        names,lookup_failures=_sinasc_maternity_names([row["cnes"] for row in selected])
        management_by_cnes={}; management_updated={}
    for row in selected:
        row["name"]=names.get(row["cnes"]) or ("Estabelecimento sem CNES informado" if row["cnes"]=="0000000" else f"CNES {row['cnes']}")
        for result,numerator,denominator in (("cesareanPct","cesarean","deliveryKnown"),("prenatal7Pct","prenatal7","prenatalKnown"),("prematurePct","premature","gestationKnown"),("lowWeightPct","lowWeight","weightKnown")):
            row[result]=round(100*row[numerator]/row[denominator],1) if row[denominator] else None
    selected.sort(key=lambda row:(-row["births"],row["name"].casefold()))
    totals={key:sum(row[key] for row in selected) for key in SINASC_METRIC_KEYS}
    columns=[{"id":"maternity","label":"ESTABELECIMENTO DO NASCIMENTO","kind":"primary","primaryField":"name","secondaryField":"cnes","secondaryPrefix":"CNES ","filterFields":["name","cnes"],"sortField":"name","type":"text","sticky":True}]
    for field,label in (("births","NASCIDOS VIVOS"),("cesarean","NASCIDOS POR CESÁREA"),("cesareanPct","CESÁREA %"),("vaginal","NASCIDOS POR PARTO VAGINAL"),("prenatal7","PRÉ-NATAL · 7+ CONSULTAS"),("prenatal7Pct","PRÉ-NATAL 7+ %"),("prenatal0to3","PRÉ-NATAL · 0 A 3"),("earlyPrenatal","INÍCIO ATÉ O 3º MÊS"),("premature","PREMATUROS"),("prematurePct","PREMATURIDADE %"),("lowWeight","BAIXO PESO"),("lowWeightPct","BAIXO PESO %"),("teenMothers","NASCIDOS DE MÃES < 20"),("mothers35","NASCIDOS DE MÃES ≥ 35"),("lowApgar5","APGAR 5º MIN < 7"),("anomalies","ANOMALIAS REGISTRADAS"),("localResidence","RESIDENTES DO MUNICÍPIO"),("outsideResidence","RESIDENTES DE FORA")):
        columns.append({"id":field,"label":label,"field":field,"metricId":field if not field.endswith("Pct") else None,"type":"percent" if field.endswith("Pct") else "number","decimals":1 if field.endswith("Pct") else 0})
    columns.append({"id":"detail","label":"DETALHAMENTO","kind":"action","actionLabel":"Detalhar →"})
    metrics=[{"id":column["metricId"],"label":column["label"],"decimals":0} for column in columns if column.get("metricId")]
    municipality_name=_report_label(payload.get("municipalityName") or "") or f"Município {municipality}"
    notes=[f"Fonte: SINASC, CSV anual oficial {year}, atualizado em {data['updatedAt']}. Município de ocorrência do nascimento: {municipality_name} ({municipality}).",
        "Cada registro representa um nascido vivo, não um parto. Incluídos nascimentos em hospital ou outro estabelecimento de saúde; nascimentos domiciliares e outros locais ficam fora deste relatório por estabelecimento.",
        "Percentuais usam somente registros com a informação correspondente preenchida: tipo de parto, consultas de pré-natal, idade gestacional ou peso. Pré-natal de 7+ consultas não mede sozinho a qualidade do cuidado. Quando o número exato de consultas não está disponível, utiliza-se a faixa registrada no SINASC.",
        "Prematuridade: menos de 37 semanas. Baixo peso: menos de 2.500 g. Baixo Apgar: menos de 7 no 5º minuto. Nome do estabelecimento consultado no CNES atual; os demais dados são do SINASC no ano selecionado.",
        *( [f"{totals['unknownResidence']} registro(s) não tinham município de residência identificável e não entram nas duas colunas de residência."] if totals["unknownResidence"] else [] ),
        *( [f"O CNES não respondeu para {lookup_failures} estabelecimento(s); seus códigos e indicadores foram preservados."] if lookup_failures else [] ),
        *( ["Este arquivo é uma prévia e os dados ainda podem ser revistos pela fonte oficial."] if year>=date.today().year-1 else [] )]
    if selected_filters:
        notes.insert(1,f"{len(selected_filters)} filtro(s) opcional(is) aplicado(s) aos registros antes de calcular os totais.")
        if management_selected:
            manager_dates=sorted({value for value in management_updated.values() if value})
            notes.insert(2,"Gestão consultada no cadastro atual do CNES; a classificação pode ser diferente da competência histórica do nascimento.")
            if manager_dates: notes.insert(3,f"O CNES informa datas de atualização entre {manager_dates[0]} e {manager_dates[-1]} para as unidades consultadas.")
    empty_message="Nenhum nascimento corresponde aos filtros selecionados neste período. Ajuste ou remova um filtro para ampliar o recorte." if selected_filters else f"O arquivo oficial do SINASC de {year} ainda não apresenta nascimentos em estabelecimentos de {municipality_name} em {month:02d}/{year}. Isso pode refletir atraso de atualização; não confirma ausência de nascimentos."
    if progress: progress(98,"Concluindo o perfil materno-infantil")
    return {"ok":True,"report":"sinasc-maternidades","view":"full","flatTable":True,"file":"SINASC · CSV oficial","year":year,"month":month,"uf":uf,"state":PREDEFINED_UF_NAMES[uf],"municipality":municipality_name,"municipalityCode":municipality,"updatedAt":data["updatedAt"],"rows":selected,"records":totals["births"],"columns":columns,"metrics":metrics,"kpis":[{"label":"NASCIDOS VIVOS","value":{"value":totals["births"]}},{"label":"UNIDADES COM REGISTROS","value":{"value":len(selected)}},{"label":"NASCIDOS POR CESÁREA · TIPO INFORMADO","value":{"value":round(100*totals["cesarean"]/totals["deliveryKnown"],1),"decimals":1,"suffix":"%"} if totals["deliveryKnown"] else {"text":"—"}},{"label":"BAIXO PESO · PESOS INFORMADOS","value":{"value":round(100*totals["lowWeight"]/totals["weightKnown"],1),"decimals":1,"suffix":"%"} if totals["weightKnown"] else {"text":"—"}}],"notes":notes,"emptyStateMessage":empty_message,"cachedAt":time.time()}

def predefined_sinasc_maternity_detail(payload: dict[str,Any], progress=None):
    source=predefined_sinasc_maternity({**payload,"view":"full"},progress)
    cnes=re.sub(r"\D","",str(payload.get("establishmentCode") or ""))
    if not re.fullmatch(r"\d{7}",cnes): raise ValueError("Selecione um estabelecimento válido para detalhar.")
    selected=next((row for row in source["rows"] if row["cnes"]==cnes),None)
    if not selected: raise ValueError("Este estabelecimento não tem nascimentos no período selecionado.")
    year=source["year"]; month=source["month"]; municipality=source["municipalityCode"]
    target=cache_target("sinasc_maternity",{"version":5,"year":year,"uf":source["uf"]}).with_suffix(".sqlite3")
    selected_filters=_sinasc_selected_filters(payload)
    if progress: progress(94,"Preparando os registros do estabelecimento")
    with sqlite3.connect(str(target)) as db:
        db.row_factory=sqlite3.Row
        records=[record for record in db.execute("SELECT * FROM births WHERE month=? AND occurrence=? AND cnes=? ORDER BY birth_date,rowid",(month,municipality,cnes)) if _sinasc_matches_filters(record,selected_filters)]
    try: residence_names=_sinan_ibge_municipalities()
    except (OSError,ValueError,TimeoutError,urllib.error.URLError): residence_names={}
    gestation_bands={"1":"Menos de 22","2":"22 a 27","3":"28 a 31","4":"32 a 36","5":"37 a 41","6":"42 ou mais"}
    prenatal_bands={"1":"Nenhuma","2":"1 a 3","3":"4 a 6","4":"7 ou mais"}
    education_labels={"0":"Sem escolaridade","1":"Fundamental I","2":"Fundamental II","3":"Ensino médio","4":"Superior incompleto","5":"Superior completo"}
    race_labels={"1":"Branca","2":"Preta","3":"Amarela","4":"Parda","5":"Indígena"}
    pregnancy_labels={"1":"Única","2":"Dupla","3":"Tripla ou mais"}
    rows=[]
    for index,birth in enumerate(records,1):
        birth_date=birth["birth_date"]; residence=birth["residence"]; sex=birth["sex"]; age=birth["maternal_age"]; delivery=birth["delivery"]
        prenatal=birth["prenatal"]; start=birth["prenatal_start"]; gestation=birth["gestation"]; weight=birth["weight"]
        apgar1=birth["apgar1"]; apgar5=birth["apgar5"]; anomaly=birth["anomaly"]
        residence_valid=bool(re.fullmatch(r"\d{6}",residence or "") and residence[:2] in PREDEFINED_UF_CODES.values())
        gestation_label=gestation_bands.get(gestation[6:],"Não informado")+" semanas (faixa)" if gestation.startswith("faixa:") else f"{gestation} semanas" if gestation.isdigit() else "Não informado"
        prenatal_label=prenatal_bands.get(prenatal[6:],"Não informado")+" (faixa)" if prenatal.startswith("faixa:") else str(int(prenatal)) if prenatal.isdigit() else "Não informado"
        birth_metrics=json.loads(birth["metrics"])
        rows.append({"sequence":index,"birthDate":date.fromisoformat(birth_date).strftime("%d/%m/%Y"),"birthDateSort":birth_date,"residenceCode":residence if residence_valid else "","residenceName":residence_names.get(residence,f"Município {residence}") if residence_valid else "Não informado","sex":{"1":"Masculino","2":"Feminino"}.get(sex,"Não informado"),"maternalAge":int(age) if age.isdigit() and 10<=int(age)<=60 else None,"maternalEducation":education_labels.get(birth["education"],"Não informado"),"maternalRace":race_labels.get(birth["race"],"Não informado"),"pregnancy":pregnancy_labels.get(birth["pregnancy"],"Não informado"),"delivery":{"1":"Vaginal","2":"Cesárea"}.get(delivery,"Não informado"),"prenatal":prenatal_label,"prenatalStart":f"{int(start)}º mês" if start.isdigit() and 1<=int(start)<=9 else "Não informado","gestation":gestation_label,"weight":int(weight) if weight.isdigit() and 100<=int(weight)<=8000 else None,"apgar1":int(apgar1) if apgar1.isdigit() and 0<=int(apgar1)<=10 else None,"apgar5":int(apgar5) if apgar5.isdigit() and 0<=int(apgar5)<=10 else None,"anomaly":{"1":"Sim","2":"Não"}.get(anomaly,"Não informado"),"anomalyCode":birth["anomaly_code"] or "Não informado","isPremature":birth_metrics.get("premature",0),"isLowWeight":birth_metrics.get("lowWeight",0)})
    columns=[{"id":"sequence","label":"REGISTRO","field":"sequence","type":"number","decimals":0,"sticky":True},
        {"id":"birthDate","label":"DATA DO NASCIMENTO","field":"birthDate","sortField":"birthDateSort","type":"text"},
        {"id":"residence","label":"MUNICÍPIO DE RESIDÊNCIA","primaryField":"residenceName","secondaryField":"residenceCode","type":"text","filterFields":["residenceName","residenceCode"]},
        {"id":"sex","label":"SEXO DO NASCIDO VIVO","field":"sex","type":"text"},
        {"id":"maternalAge","label":"IDADE DA MÃE · ANOS","field":"maternalAge","type":"number","decimals":0},
        {"id":"maternalEducation","label":"ESCOLARIDADE DA MÃE","field":"maternalEducation","type":"text"},
        {"id":"maternalRace","label":"RAÇA/COR DA MÃE","field":"maternalRace","type":"text"},
        {"id":"pregnancy","label":"TIPO DE GESTAÇÃO","field":"pregnancy","type":"text"},
        {"id":"delivery","label":"TIPO DE PARTO","field":"delivery","type":"text"},
        {"id":"prenatal","label":"CONSULTAS DE PRÉ-NATAL","field":"prenatal","type":"text"},
        {"id":"prenatalStart","label":"INÍCIO DO PRÉ-NATAL","field":"prenatalStart","type":"text"},
        {"id":"gestation","label":"IDADE GESTACIONAL","field":"gestation","type":"text"},
        {"id":"weight","label":"PESO AO NASCER · G","field":"weight","type":"number","decimals":0},
        {"id":"apgar1","label":"APGAR · 1º MINUTO","field":"apgar1","type":"number","decimals":0},
        {"id":"apgar5","label":"APGAR · 5º MINUTO","field":"apgar5","type":"number","decimals":0},
        {"id":"anomaly","label":"ANOMALIA REGISTRADA","field":"anomaly","type":"text"},
        {"id":"anomalyCode","label":"CÓDIGO DA ANOMALIA · CID-10","field":"anomalyCode","type":"text"}]
    result={**source,"view":"detail","rows":rows,"records":len(rows),"columns":columns,"metrics":[],"establishmentCode":cnes,"establishmentName":selected["name"],"kpis":[{"label":"NASCIDOS VIVOS","value":{"value":len(rows)}},{"label":"NASCIDOS POR CESÁREA","value":{"value":sum(row["delivery"]=="Cesárea" for row in rows)}},{"label":"PREMATUROS","value":{"value":selected["premature"]}},{"label":"BAIXO PESO","value":{"value":selected["lowWeight"]}}],"notes":["Cada linha representa um nascido vivo no arquivo público do SINASC. Não são exibidos nomes, CPF, CNS ou outros identificadores pessoais.","Campos ausentes ou ignorados aparecem como não informados. Quando apenas a faixa de pré-natal ou gestação está disponível, ela é identificada na célula.",source["notes"][0],*(["Este arquivo é uma prévia e os dados ainda podem ser revistos pela fonte oficial."] if year>=date.today().year-1 else [])]}
    if progress: progress(98,"Concluindo o detalhamento dos nascimentos")
    return result

def _sim_cid_names():
    # Descrições de três caracteres da tabela CID distribuída no TAB_SIA oficial.
    path=Path(__file__).parent/"data"/"cid10-three.json"
    try: return json.loads(path.read_text(encoding="utf-8"))
    except (OSError,ValueError): return {}

def _public_health_date(raw: Any):
    value=str(raw or "").strip()
    try:
        if re.fullmatch(r"\d{8}",value): return date(int(value[4:]),int(value[2:4]),int(value[:2]))
        return date.fromisoformat(value[:10])
    except (ValueError,TypeError): return None

def _sim_infant_source(year: int, progress=None):
    """One annual resident-based summary, shared by every municipality and month."""
    target=cache_target("sim_infant",{"version":3,"year":year})
    lifetime=24*3600 if year==date.today().year else 30*86400
    with interprocess_lock(target.with_suffix(".lock")):
        cached=cache_read(target)
        if isinstance(cached,dict) and isinstance(cached.get("groups"),list) and time.time()-float(cached.get("fetched_at",0))<lifetime:
            if progress: progress(48,f"Usando o resumo anual de mortalidade infantil {year}")
            return cached
        if progress: progress(3,f"Consultando óbitos infantis do SIM {year}")
        archive,updated_at=_sinan_dengue_archive(year,"sim-mortalidade",progress)
        groups=[]; scanned=0; ignored_age=0
        try:
            with zipfile.ZipFile(archive) as bundle:
                expected=f"Mortalidade_Geral_{year}.csv"
                matches=[item for item in bundle.infolist() if not item.is_dir() and item.filename.replace("\\","/").rsplit("/",1)[-1].casefold()==expected.casefold()]
                if len(matches)!=1 or not 0<matches[0].file_size<=SINAN_DENGUE_CSV_MAX_BYTES: raise ValueError("O pacote do SIM não contém o CSV esperado.")
                with bundle.open(matches[0]) as binary, io.TextIOWrapper(binary,encoding="latin1",newline="") as stream:
                    reader=csv.reader(stream,delimiter=";")
                    fields={name.lstrip("\ufeff").strip().upper():index for index,name in enumerate(next(reader))}
                    if not {"DTOBITO","DTNASC","CODMUNRES","CAUSABAS","TIPOBITO"}.issubset(fields): raise ValueError("O CSV do SIM não contém os campos necessários à mortalidade infantil.")
                    def field(row,key):
                        pos=fields.get(key)
                        return row[pos].strip() if pos is not None and pos<len(row) else ""
                    for row in reader:
                        scanned+=1
                        if progress and scanned%50000==0: progress(min(48,31+int(17*binary.tell()/max(1,matches[0].file_size))),f"Lendo SIM {year} · {scanned:,} registros".replace(",","."))
                        if field(row,"TIPOBITO")!="2": continue
                        death=_public_health_date(field(row,"DTOBITO"))
                        birth=_public_health_date(field(row,"DTNASC"))
                        if death is None or death.year!=year: continue
                        age=(death-birth).days if birth else None
                        if age is None: ignored_age+=1; continue
                        if age is None or not 0<=age<=364: continue
                        residence=re.sub(r"\D","",field(row,"CODMUNRES"))[:6]
                        if not re.fullmatch(r"\d{6}",residence): continue
                        cid=re.sub(r"[^A-Z0-9]","",field(row,"CAUSABAS").upper())[:4] or "NI"
                        sex_raw=field(row,"SEXO").upper(); sex_code="male" if sex_raw in {"1","M"} else "female" if sex_raw in {"2","F"} else "unknown"
                        sex={"male":"Masculino","female":"Feminino"}.get(sex_code,"Não informado")
                        race_raw=field(row,"RACACOR"); race_code=race_raw if race_raw in {"1","2","3","4","5"} else "unknown"
                        race={"1":"Branca","2":"Preta","3":"Amarela","4":"Parda","5":"Indígena"}.get(race_code,"Não informada")
                        place_raw=field(row,"LOCOCOR"); place_code=place_raw if place_raw in {"1","2","3","4","5","6"} else "unknown"
                        place={"1":"Hospital","2":"Outro estabelecimento de saúde","3":"Domicílio","4":"Via pública","5":"Outro local","6":"Aldeia indígena"}.get(place_code,"Não informado")
                        delivery_raw=field(row,"PARTO"); delivery_code=delivery_raw if delivery_raw in {"1","2"} else "unknown"
                        delivery={"1":"Vaginal","2":"Cesáreo"}.get(delivery_code,"Não informado")
                        care_raw=field(row,"ASSISTMED"); care_code=care_raw if care_raw in {"1","2"} else "unknown"
                        care={"1":"Sim","2":"Não"}.get(care_code,"Não informado")
                        weight=field(row,"PESO"); weight=int(weight) if weight.isdigit() and 200<=int(weight)<=8000 else None
                        gestation=field(row,"SEMAGESTAC"); gestation=int(gestation) if gestation.isdigit() and 18<=int(gestation)<=45 else None
                        mother_age=field(row,"IDADEMAE"); mother_age=int(mother_age) if mother_age.isdigit() and 10<=int(mother_age)<=60 else None
                        age_band="early" if age<=6 else "late" if age<=27 else "post"
                        weight_band="unknown" if weight is None else "under1500" if weight<1500 else "1500-2499" if weight<2500 else "2500+"
                        gestation_band="unknown" if gestation is None else "under28" if gestation<28 else "28-31" if gestation<=31 else "32-36" if gestation<=36 else "37-41" if gestation<=41 else "42+"
                        maternal_age_band="unknown" if mother_age is None else "under20" if mother_age<20 else "20-34" if mother_age<35 else "35+"
                        establishment=re.sub(r"\D","",field(row,"CODESTAB"))[:7]
                        occurrence=re.sub(r"\D","",field(row,"CODMUNOCOR"))[:6]
                        groups.append({"municipalityCode":residence,"month":death.month,"causeCode":cid,"causeGroup":cid[:3] if re.fullmatch(r"[A-Z]\d{2}[A-Z0-9]?",cid) else "NI","deaths":1,"early":int(age<=6),"late":int(7<=age<=27),"post":int(age>=28),"ageDays":age,"ageBand":age_band,"ageGroup":"0 a 6 dias" if age<=6 else "7 a 27 dias" if age<=27 else "28 a 364 dias","sex":sex,"sexCode":sex_code,"race":race,"raceCode":race_code,"place":place,"placeCode":place_code,"delivery":delivery,"deliveryCode":delivery_code,"medicalCare":care,"medicalCareCode":care_code,"birthWeight":weight,"birthWeightBand":weight_band,"gestationWeeks":gestation,"gestationBand":gestation_band,"maternalAge":mother_age,"maternalAgeBand":maternal_age_band,"establishmentCode":establishment if len(establishment)==7 else "","occurrenceCode":occurrence if len(occurrence)==6 else ""})
        finally: archive.unlink(missing_ok=True)
        result={"fetched_at":time.time(),"updatedAt":updated_at,"groups":groups,"ignoredAge":ignored_age}
        cache_write(target,result,max_bytes=80_000_000,keep=8)
        return result

def _sinasc_resident_births(year: int, progress=None):
    target=cache_target("sinasc_resident_births",{"version":1,"year":year})
    lifetime=24*3600 if year==date.today().year else 30*86400
    with interprocess_lock(target.with_suffix(".lock")):
        cached=cache_read(target)
        if isinstance(cached,dict) and isinstance(cached.get("groups"),list) and time.time()-float(cached.get("fetched_at",0))<lifetime:
            if progress: progress(90,f"Usando nascimentos por residência de {year}")
            return cached
        archive,updated_at=_sinasc_archive(year,progress)
        groups={}; scanned=0
        with zipfile.ZipFile(archive) as bundle:
            expected=f"SINASC_{year}.csv"
            matches=[item for item in bundle.infolist() if not item.is_dir() and item.filename.replace("\\","/").rsplit("/",1)[-1].casefold()==expected.casefold()]
            if len(matches)!=1 or not 0<matches[0].file_size<=2*1024*1024*1024: raise ValueError("O pacote do SINASC não contém o CSV esperado.")
            with bundle.open(matches[0]) as binary, io.TextIOWrapper(binary,encoding="latin1",newline="") as stream:
                reader=csv.reader(stream,delimiter=";")
                fields={name.lstrip("\ufeff").strip().upper():index for index,name in enumerate(next(reader))}
                if not {"CODMUNRES","DTNASC"}.issubset(fields): raise ValueError("O CSV do SINASC não contém residência e data do nascimento.")
                residence_index=fields["CODMUNRES"]; birth_index=fields["DTNASC"]
                for row in reader:
                    scanned+=1
                    if progress and scanned%100000==0: progress(min(90,49+int(41*binary.tell()/max(1,matches[0].file_size))),f"Lendo SINASC {year} · {scanned:,} nascimentos".replace(",","."))
                    if max(residence_index,birth_index)>=len(row): continue
                    birth=_public_health_date(row[birth_index]); residence=re.sub(r"\D","",row[residence_index])[:6]
                    if birth is None or birth.year!=year or not re.fullmatch(r"\d{6}",residence): continue
                    key=(residence,birth.month)
                    groups[key]=groups.get(key,0)+1
        result={"fetched_at":time.time(),"updatedAt":updated_at,"groups":[{"municipalityCode":municipality,"month":month,"births":count} for (municipality,month),count in groups.items()]}
        cache_write(target,result,max_bytes=5_000_000,keep=8)
        return result

def _alias_cnes_management(raw: Any) -> Any:
    # A tela envia o filtro de gestão do CNES pelo nome do filtro ("cnesManagement"); o motor usa "cnesManagementCode".
    if isinstance(raw,dict) and "cnesManagement" in raw and "cnesManagementCode" not in raw:
        raw={**raw,"cnesManagementCode":raw.get("cnesManagement")}
        raw.pop("cnesManagement",None)
    return raw

def _sim_infant_selected_filters(payload: dict[str,Any]) -> dict[str,set[str]]:
    allowed={
        "cnesManagementCode":{"MUNICIPAL","ESTADUAL","DUPLA","NAO_INFORMADA"},
        "ageBand":{"early","late","post"},"sex":{"male","female","unknown"},
        "race":{"1","2","3","4","5","unknown"},"causeGroup":set(_sim_cid_names())|{"NI"},
        "birthWeightBand":{"under1500","1500-2499","2500+","unknown"},
        "gestationBand":{"under28","28-31","32-36","37-41","42+","unknown"},
        "maternalAgeBand":{"under20","20-34","35+","unknown"},"delivery":{"1","2","unknown"},
        "deathPlace":{"1","2","3","4","5","6","unknown"},"medicalCare":{"1","2","unknown"},
        "occurrenceMunicipality":set(),
    }
    raw=_alias_cnes_management(payload.get("simInfantFilters") or {})
    if not isinstance(raw,dict) or len(raw)>len(allowed): raise ValueError("Os filtros de mortalidade infantil são inválidos.")
    selected={}
    for key,values in raw.items():
        if key not in allowed or not isinstance(values,list) or len(values)>6000: raise ValueError("A seleção de filtros da mortalidade infantil é inválida ou extensa demais.")
        clean={str(value).strip() for value in values if str(value).strip()}
        if key in {"occurrenceMunicipality"}:
            if any(not re.fullmatch(r"\d{6}",value) for value in clean): raise ValueError("Selecione municípios válidos para o local do óbito.")
        elif not clean.issubset(allowed[key]): raise ValueError("A seleção contém uma categoria inválida da mortalidade infantil.")
        if clean: selected[key]=clean
    return selected

def predefined_sim_infant_mortality(payload: dict[str,Any], progress=None):
    year=payload.get("year"); month=payload.get("month"); uf=str(payload.get("uf") or "").upper(); municipality=str(payload.get("municipalityCode") or "")
    if not isinstance(year,int) or not 2010<=year<=date.today().year or not isinstance(month,int) or not 1<=month<=12: raise ValueError("Selecione ano e mês válidos a partir de 2010.")
    if uf not in PREDEFINED_UF_CODES or not re.fullmatch(r"\d{6}",municipality) or municipality[:2]!=PREDEFINED_UF_CODES[uf]: raise ValueError("Selecione um município de residência válido.")
    if str(payload.get("view") or "full")!="full": raise ValueError("Selecione uma visão válida do relatório.")
    selected_filters=_sim_infant_selected_filters(payload)
    sim=_sim_infant_source(year,progress)
    sinasc=_sinasc_resident_births(year,progress)
    cid_names=_sim_cid_names(); rows=[]
    try: municipality_names=_sinan_ibge_municipalities()
    except Exception: municipality_names={}
    management_selected=selected_filters.get("cnesManagementCode",set())
    management_by_cnes={}
    management_lookup_failed=0
    if management_selected:
        cnes_codes=sorted({str(item.get("establishmentCode") or "") for item in sim["groups"] if item.get("municipalityCode")==municipality and item.get("month")==month and re.fullmatch(r"\d{7}",str(item.get("establishmentCode") or ""))})
        management_by_cnes,_,management_lookup_failed=_sinan_cnes_unit_metadata(cnes_codes,year,month,progress)
        if management_lookup_failed:
            raise RuntimeError("Não foi possível confirmar a gestão de todas as unidades no CNES. Tente novamente quando o cadastro estiver disponível.")
    def matches(item):
        values={"ageBand":item.get("ageBand","unknown"),"sex":item.get("sexCode","unknown"),"race":item.get("raceCode","unknown"),"causeGroup":item.get("causeGroup","NI"),"birthWeightBand":item.get("birthWeightBand","unknown"),"gestationBand":item.get("gestationBand","unknown"),"maternalAgeBand":item.get("maternalAgeBand","unknown"),"delivery":item.get("deliveryCode","unknown"),"deathPlace":item.get("placeCode","unknown"),"medicalCare":item.get("medicalCareCode","unknown"),"occurrenceMunicipality":item.get("occurrenceCode","")}
        if management_selected:
            establishment=str(item.get("establishmentCode") or "")
            if not re.fullmatch(r"\d{7}",establishment) or management_by_cnes.get(establishment,{}).get("management") not in management_selected: return False
        return all(values[key] in values_selected for key,values_selected in selected_filters.items() if key!="cnesManagementCode")
    for item in sim["groups"]:
        if item["municipalityCode"]!=municipality or item["month"]!=month or not matches(item): continue
        cid=item["causeCode"]; cid3=cid[:3]
        chapter=next((label for start,end,label in SIM_CID_CHAPTERS if start<=cid3<=end),"Não classificado")
        occurrence=item.get("occurrenceCode") or ""
        rows.append({**item,"causeName":cid_names.get(cid,cid_names.get(cid3,"Descrição CID não disponível")),"chapterName":chapter,"occurrenceName":municipality_names.get(occurrence,f"Município {occurrence}" if occurrence else "Não informado")})
    rows.sort(key=lambda item:(item["ageDays"],item["causeCode"]))
    births=sum(item["births"] for item in sinasc["groups"] if item["municipalityCode"]==municipality and item["month"]==month)
    if progress: progress(98,"Preparando mortalidade infantil e nascidos vivos")
    municipality_name=str(payload.get("municipalityName") or municipality)[:120]
    filter_labels={"cnesManagementCode":"Gestão do estabelecimento de ocorrência","ageBand":"Faixa etária do óbito","sex":"Sexo da criança","race":"Raça/cor da criança","causeGroup":"Causa básica · CID-10","birthWeightBand":"Peso ao nascer","gestationBand":"Semanas de gestação","maternalAgeBand":"Idade da mãe","delivery":"Tipo de parto","deathPlace":"Local de ocorrência","medicalCare":"Assistência médica","occurrenceMunicipality":"Município de ocorrência"}
    filter_values={"cnesManagementCode":{"MUNICIPAL":"Gestão municipal","ESTADUAL":"Gestão estadual","DUPLA":"Dupla gestão","NAO_INFORMADA":"Gestão não informada"},"ageBand":{"early":"0 a 6 dias","late":"7 a 27 dias","post":"28 a 364 dias"},"sex":{"male":"Masculino","female":"Feminino","unknown":"Ignorado / não informado"},"race":{"1":"Branca","2":"Preta","3":"Amarela","4":"Parda","5":"Indígena","unknown":"Ignorada / não informada"},"birthWeightBand":{"under1500":"Menos de 1.500 g","1500-2499":"1.500 a 2.499 g","2500+":"2.500 g ou mais","unknown":"Não informado"},"gestationBand":{"under28":"Menos de 28 semanas","28-31":"28 a 31 semanas","32-36":"32 a 36 semanas","37-41":"37 a 41 semanas","42+":"42 semanas ou mais","unknown":"Não informada"},"maternalAgeBand":{"under20":"Menos de 20 anos","20-34":"20 a 34 anos","35+":"35 anos ou mais","unknown":"Não informada"},"delivery":{"1":"Vaginal","2":"Cesáreo","unknown":"Não informado"},"deathPlace":{"1":"Hospital","2":"Outro estabelecimento de saúde","3":"Domicílio","4":"Via pública","5":"Outro local","6":"Aldeia indígena","unknown":"Ignorado / não informado"},"medicalCare":{"1":"Sim","2":"Não","unknown":"Ignorada / não informada"}}
    applied_filters=[]
    for key,values in selected_filters.items():
        labels=[]
        for value in sorted(values):
            if key=="causeGroup": labels.append(f"{value} · {cid_names.get(value,'Não informada')}")
            elif key=="occurrenceMunicipality": labels.append(municipality_names.get(value,f"Município {value}"))
            else: labels.append(filter_values.get(key,{}).get(value,value))
        applied_filters.append({"label":filter_labels[key],"value":", ".join(labels)})
    return {"ok":True,"report":"sim-mortalidade-infantil","view":"full","flatTable":True,"file":"SIM · SINASC · CSV oficial","year":year,"month":month,"uf":uf,"state":PREDEFINED_UF_NAMES.get(uf,uf),"municipality":municipality_name,"municipalityCode":municipality,"rows":rows,"records":sum(item["deaths"] for item in rows),"births":births,"emptyStateMessage":f"Não há óbitos de menores de 1 ano com residência em {municipality_name} no mês {month:02d}/{year}.",
        "columns":[{"id":"cause","label":"CAUSA BÁSICA · CID-10","kind":"primary","primaryField":"causeName","secondaryField":"causeCode","filterFields":["causeName","causeCode"],"sortField":"causeName","type":"text","sticky":True},{"id":"chapter","label":"CAPÍTULO","field":"chapterName","type":"text"},{"id":"ageGroup","label":"FAIXA ETÁRIA","field":"ageGroup","type":"text"},{"id":"ageDays","label":"IDADE EM DIAS","field":"ageDays","type":"number"},{"id":"sex","label":"SEXO","field":"sex","type":"text"},{"id":"race","label":"RAÇA/COR","field":"race","type":"text"},{"id":"birthWeight","label":"PESO AO NASCER · G","field":"birthWeight","type":"number"},{"id":"gestationWeeks","label":"GESTAÇÃO · SEMANAS","field":"gestationWeeks","type":"number"},{"id":"maternalAge","label":"IDADE DA MÃE","field":"maternalAge","type":"number"},{"id":"delivery","label":"TIPO DE PARTO","field":"delivery","type":"text"},{"id":"place","label":"LOCAL DO ÓBITO","field":"place","type":"text"},{"id":"occurrence","label":"MUNICÍPIO DO ÓBITO","field":"occurrenceName","type":"text"},{"id":"establishment","label":"CNES DO ÓBITO","field":"establishmentCode","type":"text"},{"id":"medicalCare","label":"ASSISTÊNCIA MÉDICA","field":"medicalCare","type":"text"},{"id":"deaths","label":"ÓBITOS","metricId":"deaths","type":"number","decimals":0}],
        "metrics":[{"id":"deaths","label":"Óbitos < 1 ano","decimals":0}],
        "hasFilters":bool(selected_filters),"filters":applied_filters,
        "notes":[f"SIM atualizado em {sim.get('updatedAt') or 'data não informada'}; SINASC atualizado em {sinasc.get('updatedAt') or 'data não informada'}. Óbitos pela residência da criança e nascidos vivos pela residência da mãe, independentemente do local de ocorrência.","Cada linha da tabela é um registro público não fetal do SIM, sem nome, documento ou datas exatas. Os campos de peso, gestação, idade da mãe, parto, local e assistência aparecem somente quando informados. A faixa etária usa a diferença entre data de nascimento e data do óbito; registros sem as duas datas válidas não entram no numerador.","A taxa anual bruta por mil nascidos vivos só é mostrada para um ano completo anterior ao atual e sem filtros de mortalidade. A contagem de nascidos vivos é da população residente no município e período, mesmo quando filtros de perfil do óbito são aplicados. Dados recentes podem ser preliminares e revistos pelas fontes oficiais.",*( ["O filtro de gestão associa o CNES de ocorrência à classificação CNES da competência, com cadastro atual como alternativa quando o histórico não existe. Óbitos sem CNES ou sem classificação confirmável ficam fora desse recorte; os nascidos vivos usados no contexto permanecem pelo total municipal." ] if management_selected else [] )],"cachedAt":time.time()}

def _sim_mortality_age_group(value: Any) -> str:
    raw=re.sub(r"\D","",str(value or ""))
    if len(raw)!=3 or raw[0]=="9": return "unknown"
    unit=int(raw[0]); amount=int(raw[1:])
    if unit in {1,2,3}: return "under1"
    if unit==5: return "60+"
    if unit!=4: return "unknown"
    if amount<1: return "under1"
    if amount<=17: return "1-17"
    if amount<=29: return "18-29"
    if amount<=59: return "30-59"
    return "60+"

def _sim_mortality_selected_filters(payload: dict[str,Any]) -> dict[str,set[str]]:
    allowed={
        "residenceOrigin":{"local","outside","unknown"},"residenceMunicipality":set(),"naturalityMunicipality":set(),
        "ageGroup":{"under1","1-17","18-29","30-59","60+","unknown"},"sex":{"1","2","unknown"},
        "race":{"1","2","3","4","5","unknown"},"education":{"0","1","2","3","4","5","unknown"},
        "maritalStatus":{"1","2","3","4","5","unknown"},"deathPlace":{"1","2","3","4","5","6","unknown"},
        "medicalAssistance":{"1","2","unknown"},"necropsy":{"1","2","unknown"},"certifier":{"1","2","3","4","5","unknown"},
        "cnesManagementCode":{"MUNICIPAL","ESTADUAL","DUPLA","NAO_INFORMADA"}}
    raw=_alias_cnes_management(payload.get("simFilters") or {})
    if not isinstance(raw,dict) or len(raw)>len(allowed): raise ValueError("Os filtros do SIM são inválidos.")
    selected={}
    for key,values in raw.items():
        if key not in allowed or not isinstance(values,list) or len(values)>6000: raise ValueError("A seleção de filtros do SIM é inválida ou extensa demais.")
        clean={str(value).strip() for value in values if str(value).strip()}
        if key in {"residenceMunicipality","naturalityMunicipality"}:
            if any(not re.fullmatch(r"\d{6}",value) for value in clean): raise ValueError("Selecione códigos válidos de município de residência.")
        elif not clean.issubset(allowed[key]): raise ValueError("A seleção contém uma categoria SIM inválida.")
        if clean: selected[key]=clean
    return selected

def _sim_mortality_category(value: Any, choices: set[str], aliases: dict[str,str] | None = None) -> str:
    raw=str(value or "").strip().upper()
    if aliases and raw in aliases: raw=aliases[raw]
    return raw if raw in choices else "unknown"

def predefined_sim_mortality(payload: dict[str,Any], progress=None):
    """Aggregate public SIM deaths by week/cause, with optional grouped profile details."""
    year=payload.get("year"); month=payload.get("month")
    if not isinstance(year,int) or not 2000<=year<=date.today().year or not isinstance(month,int) or not 1<=month<=12: raise ValueError("Selecione um ano e um mês válidos para o SIM.")
    uf=str(payload.get("uf") or "").upper(); municipality=str(payload.get("municipalityCode") or "")
    if uf not in PREDEFINED_UF_CODES or not re.fullmatch(r"\d{6}",municipality) or municipality[:2]!=PREDEFINED_UF_CODES[uf]: raise ValueError("Selecione o município de ocorrência dos óbitos.")
    place=_report_label(payload.get("municipalityName") or "")[:100] or f"Município {municipality}"
    view=str(payload.get("view") or "full")
    if view not in {"summary","detail","full"}: raise ValueError("Selecione uma visão válida do relatório de mortalidade.")
    week_index=payload.get("weekIndex") if view=="detail" else None
    if view=="detail" and (not isinstance(week_index,int) or not 1<=week_index<=53): raise ValueError("Selecione uma semana válida para detalhar.")
    cause_code=str(payload.get("causeCode") or "").strip().upper()
    if cause_code in {"NÃO INFORMADO","NOINFORMADO"}: cause_code="NI"
    if view=="detail" and cause_code and cause_code!="NI" and not re.fullmatch(r"[A-Z]\d{2}",cause_code): raise ValueError("A causa básica selecionada para detalhamento é inválida.")
    selected_filters=_sim_mortality_selected_filters(payload)
    target=cache_target("sim_mortality",{"version":6,"year":year,"municipality":municipality})
    with interprocess_lock(target.with_suffix(".lock")):
        cached=cache_read(target)
        cache_lifetime=24*3600 if year==date.today().year else 30*86400
        if isinstance(cached,dict) and isinstance(cached.get("profiles"),list) and time.time()-float(cached.get("fetched_at",0))<cache_lifetime:
            profiles=cached["profiles"]; updated_at=cached.get("updatedAt")
        else:
            if progress: progress(5,"Baixando declarações públicas do SIM")
            archive,updated_at=_sinan_dengue_archive(year,"sim-mortalidade",progress)
            grouped={}
            jan_four=date(year,1,4); first_sunday=jan_four-timedelta(days=(jan_four.weekday()+1)%7)
            previous_first_sunday=(date(year-1,1,4)-timedelta(days=(date(year-1,1,4).weekday()+1)%7))
            next_first_sunday=(date(year+1,1,4)-timedelta(days=(date(year+1,1,4).weekday()+1)%7))
            try:
                with zipfile.ZipFile(archive) as bundle:
                    expected=f"Mortalidade_Geral_{year}.csv"
                    matches=[item for item in bundle.infolist() if not item.is_dir() and item.filename.replace("\\","/").rsplit("/",1)[-1].casefold()==expected.casefold()]
                    if len(matches)!=1 or not 0<matches[0].file_size<=SINAN_DENGUE_CSV_MAX_BYTES: raise ValueError("O pacote SIM não contém o CSV anual esperado.")
                    with bundle.open(matches[0]) as binary, io.TextIOWrapper(binary,encoding="latin1",newline="") as stream:
                        reader=csv.DictReader(stream,delimiter=";")
                        field_names={str(name or "").lstrip("\ufeff").strip().upper():name for name in (reader.fieldnames or [])}
                        required={"DTOBITO","CODMUNOCOR","CODMUNRES","CAUSABAS","TIPOBITO"}
                        if not required.issubset(field_names): raise ValueError("O CSV do SIM não contém os campos necessários ao relatório.")
                        def field(item,key):
                            actual=field_names.get(key)
                            return str(item.get(actual) or "").strip() if actual else ""
                        for number,item in enumerate(reader,1):
                            if progress and number%50000==0: progress(min(88,32+int(54*binary.tell()/max(1,matches[0].file_size))),f"Lendo óbitos do SIM · {number:,} registros".replace(",","."))
                            if re.sub(r"\D","",field(item,"CODMUNOCOR"))[:6]!=municipality: continue
                            raw=field(item,"DTOBITO")
                            if re.fullmatch(r"\d{8}",raw): day,mo,yr=int(raw[:2]),int(raw[2:4]),int(raw[4:])
                            else:
                                try: parsed=date.fromisoformat(raw[:10]); day,mo,yr=parsed.day,parsed.month,parsed.year
                                except ValueError: continue
                            try: death_date=date(yr,mo,day)
                            except ValueError: continue
                            if yr!=year or field(item,"TIPOBITO")!="2": continue
                            cause=re.sub(r"[^A-Z0-9]","",field(item,"CAUSABAS").upper())[:3] or "NI"
                            chapter=next(((start,end,label) for start,end,label in SIM_CID_CHAPTERS if start<=cause<=end),None)
                            chapter_index=SIM_CID_CHAPTERS.index(chapter)+1 if chapter else len(SIM_CID_CHAPTERS)+1
                            week_anchor=previous_first_sunday if death_date<first_sunday else next_first_sunday if death_date>=next_first_sunday else first_sunday
                            week_year=year-1 if death_date<first_sunday else year+1 if death_date>=next_first_sunday else year
                            week=(death_date-week_anchor).days//7+1
                            if not 1<=week<=53: continue
                            residence=re.sub(r"\D","",field(item,"CODMUNRES")); residence=residence[:6] if len(residence)>=6 else ""
                            if residence in {"000000","999999"}: residence=""
                            naturality=re.sub(r"\D","",field(item,"CODMUNNATU")); naturality=naturality[:6] if len(naturality)>=6 and naturality[:6] not in {"000000","999999"} else ""
                            establishment_raw=re.sub(r"\D","",field(item,"CODESTAB"))
                            establishment=establishment_raw if len(establishment_raw) in {7,8} else ""
                            sex=_sim_mortality_category(field(item,"SEXO"),{"1","2"},{"M":"1","F":"2","0":"unknown","9":"unknown","I":"unknown"})
                            race=_sim_mortality_category(field(item,"RACACOR"),{"1","2","3","4","5"})
                            education=_sim_mortality_category(field(item,"ESC2010"),{"0","1","2","3","4","5"})
                            marital=_sim_mortality_category(field(item,"ESTCIV"),{"1","2","3","4","5"})
                            death_place=_sim_mortality_category(field(item,"LOCOCOR"),{"1","2","3","4","5","6"})
                            assistance=_sim_mortality_category(field(item,"ASSISTMED"),{"1","2"})
                            necropsy=_sim_mortality_category(field(item,"NECROPSIA"),{"1","2"})
                            certifier=_sim_mortality_category(field(item,"ATESTANTE"),{"1","2","3","4","5"})
                            age_group=_sim_mortality_age_group(field(item,"IDADE"))
                            occupation=re.sub(r"\D","",field(item,"OCUP")); occupation=occupation if len(occupation)==6 and occupation not in {"000000","999999"} else ""
                            key=(mo,week,week_year,cause,chapter_index,residence,naturality,age_group,sex,race,education,marital,death_place,establishment,assistance,necropsy,certifier,occupation)
                            grouped[key]=grouped.get(key,0)+1
            finally: archive.unlink(missing_ok=True)
            fields=("month","week","weekYear","causeCode","chapterIndex","residenceCode","naturalityCode","ageGroup","sexCode","raceCode","educationCode","maritalCode","deathPlaceCode","establishmentCode","medicalAssistanceCode","necropsyCode","certifierCode","occupationCode")
            profiles=[{**dict(zip(fields,key)),"deaths":count} for key,count in grouped.items()]
            cache_write(target,{"fetched_at":time.time(),"updatedAt":updated_at,"profiles":profiles},max_bytes=48_000_000,keep=10)

    management_selected=selected_filters.get("cnesManagementCode",set())
    management_by_cnes={}; cnes_lookup_failures=0
    if management_selected:
        def normalized_cnes(value):
            code=re.sub(r"\D","",str(value or ""))
            if len(code)==8 and code.startswith("0"): code=code[-7:]
            return code if re.fullmatch(r"\d{7}",code) else ""
        establishment_codes=sorted({normalized_cnes(profile.get("establishmentCode")) for profile in profiles if normalized_cnes(profile.get("establishmentCode"))})
        metadata,_,cnes_lookup_failures=_sinan_cnes_unit_metadata(establishment_codes,year,month,progress)
        management_by_cnes={code:item.get("management") for code,item in metadata.items() if isinstance(item,dict)}
    def matches(profile):
        establishment_code=re.sub(r"\D","",str(profile.get("establishmentCode") or ""))
        if len(establishment_code)==8 and establishment_code.startswith("0"): establishment_code=establishment_code[-7:]
        values={"residenceOrigin":"local" if profile["residenceCode"]==municipality else "outside" if profile["residenceCode"] else "unknown","residenceMunicipality":profile["residenceCode"],"naturalityMunicipality":profile["naturalityCode"],"ageGroup":profile["ageGroup"],"sex":profile["sexCode"],"race":profile["raceCode"],"education":profile["educationCode"],"maritalStatus":profile["maritalCode"],"deathPlace":profile["deathPlaceCode"],"medicalAssistance":profile["medicalAssistanceCode"],"necropsy":profile["necropsyCode"],"certifier":profile["certifierCode"],"cnesManagementCode":management_by_cnes.get(establishment_code,"")}
        return all(values[key] in selected for key,selected in selected_filters.items())
    selected=[profile for profile in profiles if profile["month"]==month and matches(profile)]
    if view=="detail":
        selected=[profile for profile in selected if profile["week"]==week_index and (not cause_code or profile["causeCode"]==cause_code)]
        detail_fields=("month","week","weekYear","causeCode","chapterIndex","residenceCode","naturalityCode","ageGroup","sexCode","raceCode","educationCode","maritalCode","deathPlaceCode","establishmentCode","medicalAssistanceCode","necropsyCode","certifierCode","occupationCode")
        detail_rows={}
        for profile in selected:
            key=tuple(profile[field] for field in detail_fields); detail_rows[key]=detail_rows.get(key,0)+profile["deaths"]
        selected=[{**dict(zip(detail_fields,key)),"deaths":count} for key,count in detail_rows.items()]
    elif view in {"summary","full"}:
        grouped={}
        for profile in selected:
            key=(profile["month"],profile["week"],profile["weekYear"])+( (profile["causeCode"],profile["chapterIndex"]) if view=="full" else ())
            row=grouped.setdefault(key,{"month":key[0],"week":key[1],"weekYear":key[2],"deaths":0,"residents":0,"otherResidents":0,"unknownResidence":0})
            if view=="full": row.update({"causeCode":key[3],"chapterIndex":key[4]})
            row["deaths"]+=profile["deaths"]
            residence_key="residents" if profile["residenceCode"]==municipality else "otherResidents" if profile["residenceCode"] else "unknownResidence"
            row[residence_key]+=profile["deaths"]
        selected=list(grouped.values())

    cid_names=_sim_cid_names() if view in {"detail","full"} else {}
    rows=[]
    if view in {"summary","full"}:
        for item in selected:
            cause=item.get("causeCode","")
            chapter=next((label for start,end,label in SIM_CID_CHAPTERS if start<=cause<=end),"Causa básica não classificada") if cause and cause!="NI" else "Causa básica não classificada"
            row={**item,"code":str(item["week"]),"weekName":f"Semana {item['week']:02d}"+(f" · {item['weekYear']}" if item["weekYear"]!=year else "")}
            if view=="full": row.update({"causeCode":"Não informado" if cause=="NI" else cause,"causeName":cid_names.get(cause,"Descrição não disponível na tabela CID local"),"chapterName":chapter})
            rows.append(row)
        rows.sort(key=lambda row:(row["weekYear"],row["week"],-row["deaths"],row.get("causeCode","")))
    else:
        try: municipalities=_sinan_ibge_municipalities()
        except Exception: municipalities={}
        establishment_lookup={item["establishmentCode"]:(item["establishmentCode"] if len(item["establishmentCode"])==7 else item["establishmentCode"][1:] if len(item["establishmentCode"])==8 and item["establishmentCode"].startswith("0") else "") for item in selected if item["establishmentCode"]}
        establishment_codes=sorted({code for code in establishment_lookup.values() if code})
        if progress: progress(92,"Completando nomes de municípios e unidades do CNES")
        try: establishment_names,_=_sinasc_maternity_names(establishment_codes)
        except Exception: establishment_names={}
        labels={
            "ageGroup":{"under1":"Menor de 1 ano","1-17":"1 a 17 anos","18-29":"18 a 29 anos","30-59":"30 a 59 anos","60+":"60 anos ou mais","unknown":"Não informado"},
            "sexCode":{"1":"Masculino","2":"Feminino","unknown":"Ignorado / não informado"},"raceCode":{"1":"Branca","2":"Preta","3":"Amarela","4":"Parda","5":"Indígena","unknown":"Ignorada / não informada"},
            "educationCode":{"0":"Sem escolaridade","1":"Fundamental I","2":"Fundamental II","3":"Ensino médio","4":"Superior incompleto","5":"Superior completo","unknown":"Ignorada / não informada"},
            "maritalCode":{"1":"Solteiro(a)","2":"Casado(a)","3":"Viúvo(a)","4":"Separado(a) / divorciado(a)","5":"União estável","unknown":"Ignorada / não informada"},
            "deathPlaceCode":{"1":"Hospital","2":"Outro estabelecimento de saúde","3":"Domicílio","4":"Via pública","5":"Outro local","6":"Aldeia indígena","unknown":"Ignorado / não informado"},
            "medicalAssistanceCode":{"1":"Sim","2":"Não","unknown":"Ignorada / não informada"},"necropsyCode":{"1":"Sim","2":"Não","unknown":"Ignorada / não informada"},
            "certifierCode":{"1":"Médico assistente","2":"Médico substituto","3":"IML","4":"SVO","5":"Outro médico","unknown":"Ignorado / não informado"}}
        for item in selected:
            residence=item["residenceCode"]; naturality=item["naturalityCode"]; establishment=item["establishmentCode"]; cause=item["causeCode"]
            chapter=next((label for start,end,label in SIM_CID_CHAPTERS if start<=cause<=end),"Causa básica não classificada") if cause!="NI" else "Causa básica não classificada"
            rows.append({**item,"causeName":cid_names.get(cause,"Descrição não disponível na tabela CID local"),"causeCode":"Não informado" if cause=="NI" else cause,"chapterName":chapter,
                "residenceName":municipalities.get(residence,"Residência não informada" if not residence else f"Município {residence}"),"naturalityName":municipalities.get(naturality,"Não informado" if not naturality else f"Município {naturality}"),
                "ageGroupName":labels["ageGroup"].get(item["ageGroup"],"Não informado"),"sexName":labels["sexCode"].get(item["sexCode"],"Ignorado / não informado"),"raceName":labels["raceCode"].get(item["raceCode"],"Ignorada / não informada"),
                "educationName":labels["educationCode"].get(item["educationCode"],"Ignorada / não informada"),"maritalStatusName":labels["maritalCode"].get(item["maritalCode"],"Ignorada / não informada"),
                "deathPlaceName":labels["deathPlaceCode"].get(item["deathPlaceCode"],"Ignorado / não informado"),"establishmentName":establishment_names.get(establishment_lookup.get(establishment,"")) or (f"CNES {establishment}" if establishment else "Não informado"),
                "medicalAssistanceName":labels["medicalAssistanceCode"].get(item["medicalAssistanceCode"],"Ignorada / não informada"),"necropsyName":labels["necropsyCode"].get(item["necropsyCode"],"Ignorada / não informada"),
                "certifierName":labels["certifierCode"].get(item["certifierCode"],"Ignorado / não informado"),"occupationName":f"CBO {item['occupationCode']}" if item["occupationCode"] else "Não informado"})
        rows.sort(key=lambda row:(row["residenceName"].casefold(),row["ageGroupName"],row["sexName"],row["causeCode"]))

    if view=="detail":
        for row in rows:
            row["weekName"]=f"Semana {row['week']:02d}"
            row["residents"]=row["deaths"] if row["residenceCode"]==municipality else 0
            row["otherResidents"]=row["deaths"] if row["residenceCode"] and row["residenceCode"]!=municipality else 0
            row["unknownResidence"]=row["deaths"] if not row["residenceCode"] else 0
    total=sum(row["deaths"] for row in rows)
    resident_total=sum(row.get("residents",0) for row in rows); other_total=sum(row.get("otherResidents",0) for row in rows); unknown_total=sum(row.get("unknownResidence",0) for row in rows)
    if progress: progress(98,"Preparando o painel de mortalidade")
    week_label=f"Semana {week_index:02d}"+(f" · {cause_code}" if cause_code and cause_code!="NI" else "") if view=="detail" else None
    if view=="detail":
        columns=[{"id":"cause","label":"CAUSA BÁSICA · CID-10","kind":"primary","primaryField":"causeName","secondaryField":"causeCode","filterFields":["causeName","causeCode"],"sortField":"causeName","type":"text","sticky":True},{"id":"residence","label":"MUNICÍPIO DE RESIDÊNCIA","kind":"primary","primaryField":"residenceName","secondaryField":"residenceCode","secondaryPrefix":"IBGE ","filterFields":["residenceName","residenceCode"],"sortField":"residenceName","type":"text"}]
        columns.extend([{"id":"naturality","label":"MUNICÍPIO DE NASCIMENTO","field":"naturalityName","type":"text"},{"id":"ageGroup","label":"FAIXA ETÁRIA","field":"ageGroupName","type":"text"},{"id":"sex","label":"SEXO","field":"sexName","type":"text"},{"id":"race","label":"RAÇA/COR","field":"raceName","type":"text"},{"id":"education","label":"ESCOLARIDADE","field":"educationName","type":"text"},{"id":"maritalStatus","label":"SITUAÇÃO CONJUGAL","field":"maritalStatusName","type":"text"},{"id":"deathPlace","label":"LOCAL DO ÓBITO","field":"deathPlaceName","type":"text"},{"id":"establishment","label":"ESTABELECIMENTO DE OCORRÊNCIA","kind":"primary","primaryField":"establishmentName","secondaryField":"establishmentCode","secondaryPrefix":"CNES ","filterFields":["establishmentName","establishmentCode"],"type":"text"},{"id":"medicalAssistance","label":"ASSISTÊNCIA MÉDICA","field":"medicalAssistanceName","type":"text"},{"id":"necropsy","label":"NECROPSIA","field":"necropsyName","type":"text"},{"id":"certifier","label":"MÉDICO ATESTANTE","field":"certifierName","type":"text"},{"id":"occupation","label":"OCUPAÇÃO · CBO","field":"occupationName","type":"text"},{"id":"deaths","label":"ÓBITOS","metricId":"deaths","type":"number","decimals":0}])
    else:
        columns=[{"id":"week","label":"SEMANA","kind":"primary","primaryField":"weekName","filterFields":["weekName","week"],"sortField":"week","type":"text","sticky":True}]
        if view=="full": columns.extend([{"id":"cause","label":"CAUSA BÁSICA · CID-10","kind":"primary","primaryField":"causeName","secondaryField":"causeCode","filterFields":["causeName","causeCode"],"sortField":"causeName","type":"text"},{"id":"chapter","label":"CAPÍTULO · CID-10","field":"chapterName","type":"text"}])
        columns.extend([{"id":"deaths","label":"ÓBITOS NÃO FETAIS","metricId":"deaths","type":"number","decimals":0},{"id":"residents","label":f"RESIDENTES EM {place.upper()}","metricId":"residents","type":"number","decimals":0},{"id":"otherResidents","label":"RESIDENTES DE OUTROS MUNICÍPIOS","metricId":"otherResidents","type":"number","decimals":0},{"id":"unknownResidence","label":"RESIDÊNCIA NÃO INFORMADA","metricId":"unknownResidence","type":"number","decimals":0},{"id":"detail","label":"DETALHAMENTO","kind":"action","actionType":"sim-detail","actionLabel":"Detalhar →"}])
    metric_labels=(("deaths","Óbitos não fetais"),("residents",f"Residentes em {place}"),("otherResidents","Residentes de outros municípios"),("unknownResidence","Residência não informada"))
    filter_labels={"residenceOrigin":"Origem da residência","residenceMunicipality":"Município de residência","naturalityMunicipality":"Município de nascimento","ageGroup":"Faixa etária","sex":"Sexo","race":"Raça/cor","education":"Escolaridade","maritalStatus":"Situação conjugal","deathPlace":"Local do óbito","medicalAssistance":"Assistência médica","necropsy":"Necropsia","certifier":"Tipo de atestante","cnesManagementCode":"Gestão do estabelecimento de ocorrência"}
    filter_value_labels={"cnesManagementCode":{"MUNICIPAL":"Gestão municipal","ESTADUAL":"Gestão estadual","DUPLA":"Dupla gestão","NAO_INFORMADA":"Gestão não informada"},"residenceOrigin":{"local":f"Residente em {place}","outside":"Residente em outro município","unknown":"Residência não informada"},"ageGroup":{"under1":"Menor de 1 ano","1-17":"1 a 17 anos","18-29":"18 a 29 anos","30-59":"30 a 59 anos","60+":"60 anos ou mais","unknown":"Não informado"},"sex":{"1":"Masculino","2":"Feminino","unknown":"Ignorado / não informado"},"race":{"1":"Branca","2":"Preta","3":"Amarela","4":"Parda","5":"Indígena","unknown":"Ignorada / não informada"},"education":{"0":"Sem escolaridade","1":"Fundamental I","2":"Fundamental II","3":"Ensino médio","4":"Superior incompleto","5":"Superior completo","unknown":"Ignorada / não informada"},"maritalStatus":{"1":"Solteiro(a)","2":"Casado(a)","3":"Viúvo(a)","4":"Separado(a) / divorciado(a)","5":"União estável","unknown":"Ignorada / não informada"},"deathPlace":{"1":"Hospital","2":"Outro estabelecimento de saúde","3":"Domicílio","4":"Via pública","5":"Outro local","6":"Aldeia indígena","unknown":"Ignorado / não informado"},"medicalAssistance":{"1":"Sim","2":"Não","unknown":"Ignorada / não informada"},"necropsy":{"1":"Sim","2":"Não","unknown":"Ignorada / não informada"},"certifier":{"1":"Médico assistente","2":"Médico substituto","3":"IML","4":"SVO","5":"Outro médico","unknown":"Ignorado / não informado"}}
    filters=[{"label":filter_labels[key],"value":", ".join(filter_value_labels.get(key,{}).get(value,f"Código IBGE {value}" if key in {"residenceMunicipality","naturalityMunicipality"} else value) for value in sorted(values))} for key,values in selected_filters.items()]
    notes=[f"Fonte: SIM, arquivo anual público atualizado em {updated_at or 'data não informada'}. Recorte por município de ocorrência; competência pelo mês da data do óbito.","A tabela principal conta óbitos não fetais (TIPOBITO = 2). A semana epidemiológica é calculada pela data do óbito, de domingo a sábado. Dados recentes podem ser preliminares e revistos.","O detalhamento apresenta contagens agrupadas por residência e características disponíveis na declaração. Não exibe nomes, documentos ou datas individuais; campos ausentes são identificados como não informados.","O estabelecimento é o local de ocorrência registrado no SIM (CODESTAB), com nome consultado no CNES atual. Não significa necessariamente a unidade notificadora, e o cadastro pode diferir do histórico.",f"Residência não informada não entra nas contagens de {place} ou de outros municípios."]
    if management_selected:
        notes.insert(0,"A gestão foi vinculada ao CNES informado como estabelecimento de ocorrência, usando a competência quando disponível e o cadastro atual como alternativa. Registros sem CNES válido ou sem gestão identificada ficam fora do filtro.")
        if cnes_lookup_failures: notes.append(f"O CNES não respondeu para {cnes_lookup_failures} estabelecimento(s); registros sem gestão confirmada foram excluídos do filtro.")
    return {"ok":True,"report":"sim-mortalidade","view":view,"flatTable":True,"file":"SIM · CSV oficial","year":year,"month":month,"uf":uf,"state":PREDEFINED_UF_NAMES[uf],"municipality":place,"municipalityCode":municipality,"establishmentCode":str(week_index) if week_index else None,"establishmentName":week_label,"rows":rows,"records":total,"columns":columns,"metrics":[{"id":key,"label":label,"decimals":0} for key,label in metric_labels],"kpis":[{"label":"ÓBITOS NÃO FETAIS","value":{"value":total}},{"label":f"RESIDENTES EM {place.upper()}","value":{"value":resident_total}},{"label":"OUTROS MUNICÍPIOS","value":{"value":other_total}},{"label":"RESIDÊNCIA NÃO INFORMADA","value":{"value":unknown_total}}],"filters":filters,"emptyStateMessage":f"Não há óbitos não fetais em {place} em {month:02d}/{year} com os filtros selecionados. Os dados recentes podem ser preliminares.","notes":notes,"cachedAt":time.time()}

SRAG_METRICS=(
    ("cases","CASOS DE SRAG"),("influenza","INFLUENZA"),("covid","COVID-19"),
    ("vsr","VSR"),("otherViral","OUTROS VÍRUS"),("otherAgent","OUTROS AGENTES"),
    ("unspecified","SEM AGENTE DEFINIDO"),("icu","UTI"),("deaths","ÓBITOS"),
)
SRAG_AGE_GROUPS=(("lt1","Menor de 1 ano"),("1to4","1 a 4 anos"),("5to19","5 a 19 anos"),("20to39","20 a 39 anos"),("40to59","40 a 59 anos"),("60plus","60 anos ou mais"),("unknown","Idade não informada"))

def _srag_age_group(row, fields):
    unit=row[fields["TP_IDADE"]].strip()
    raw=row[fields["NU_IDADE_N"]].strip()
    if not raw.isdigit(): return "unknown"
    age=int(raw)
    if unit in {"1","2"}: return "lt1"
    if unit!="3": return "unknown"
    if age<1: return "lt1"
    if age<5: return "1to4"
    if age<20: return "5to19"
    if age<40: return "20to39"
    if age<60: return "40to59"
    return "60plus"

def _srag_source(year: int, municipality: str, progress=None):
    """Read one official annual SIVEP-Gripe CSV as a stream; cache only municipal aggregates."""
    target=cache_target("srag_weekly",{"version":1,"year":year,"municipality":municipality})
    with interprocess_lock(target.with_suffix(".lock")):
        cached=cache_read(target)
        ttl=12*3600 if year==date.today().year else 30*86400
        if isinstance(cached,dict) and isinstance(cached.get("weeks"),list) and time.time()-float(cached.get("fetched_at",0))<ttl:
            return cached
        if progress: progress(5,"Localizando o banco público do SIVEP-Gripe")
        catalog_url="https://dadosabertos.saude.gov.br/dataset/srag-2019-a-2026"
        request=urllib.request.Request(catalog_url,headers={"User-Agent":"TabulaSUS/1.0","Accept":"text/html"})
        with open_verified_https(request,"dadosabertos.saude.gov.br",35) as response:
            catalog=response.read(8*1024*1024+1)
        if len(catalog)>8*1024*1024: raise ValueError("O catálogo oficial da SRAG excedeu o limite de leitura.")
        pattern=rf"https://s3\.sa-east-1\.amazonaws\.com/ckan\.saude\.gov\.br/SRAG/{year}/INFLUD{year%100:02d}-\d{{2}}-\d{{2}}-\d{{4}}\.csv"
        links=set(re.findall(pattern,catalog.decode("utf-8","replace"),flags=re.I))
        if not links: raise ValueError(f"O catálogo oficial ainda não oferece o arquivo CSV de SRAG para {year}.")
        def source_date(url):
            match=re.search(r"-(\d{2})-(\d{2})-(\d{4})\.csv$",url)
            return (int(match[3]),int(match[2]),int(match[1])) if match else (0,0,0)
        url=max(links,key=source_date)
        updated_at="-".join(str(part).zfill(2 if index else 4) for index,part in enumerate(source_date(url)))
        if isinstance(cached,dict) and isinstance(cached.get("weeks"),list) and cached.get("sourceUrl")==url:
            cached["fetched_at"]=time.time()
            cache_write(target,cached,max_bytes=20_000_000,keep=8)
            return cached
        if progress: progress(10,"Lendo o arquivo anual de SRAG · primeira consulta pode levar alguns minutos")
        request=urllib.request.Request(url,headers={"User-Agent":"TabulaSUS/1.0","Accept":"text/csv"})
        grouped={}; age_grouped={}; read_count=0
        with open_verified_https(request,SINAN_DENGUE_ARCHIVE_HOST,120) as response:
            size=int(response.headers.get("Content-Length") or 0)
            if not 0<size<=700*1024*1024: raise ValueError("O tamanho do arquivo oficial de SRAG não está dentro do limite seguro.")
            with io.TextIOWrapper(response,encoding="utf-8-sig",errors="replace",newline="") as stream:
                reader=csv.reader(stream,delimiter=";")
                headers={name.strip().strip('"'):index for index,name in enumerate(next(reader,[]))}
                needed={"DT_SIN_PRI","SEM_PRI","CO_MUN_RES","CLASSI_FIN","PCR_VSR","AN_VSR","UTI","EVOLUCAO","TP_IDADE","NU_IDADE_N"}
                if not needed.issubset(headers): raise ValueError("O arquivo oficial de SRAG não contém os campos necessários ao relatório.")
                for row in reader:
                    read_count+=1
                    if read_count%10000==0 and progress:
                        remaining=getattr(response,"length",None)
                        percent=12+int(75*(size-remaining)/size) if isinstance(remaining,int) else 12
                        progress(min(87,percent),f"Lendo notificações de SRAG · {read_count:,} registros".replace(",","."))
                    if len(row)<len(headers) or row[headers["CO_MUN_RES"]].strip()!=municipality: continue
                    raw_date=row[headers["DT_SIN_PRI"]].strip()[:10]
                    try: onset=date.fromisoformat(raw_date)
                    except ValueError: continue
                    if onset.year!=year: continue
                    raw_week=row[headers["SEM_PRI"]].strip()
                    if not raw_week.isdigit() or not 1<=int(raw_week)<=53: continue
                    week=int(raw_week); month=onset.month
                    classification=row[headers["CLASSI_FIN"]].strip()
                    if classification=="1": agent="influenza"
                    elif classification=="5": agent="covid"
                    elif classification=="2": agent="vsr" if row[headers["PCR_VSR"]].strip()=="1" or row[headers["AN_VSR"]].strip()=="1" else "otherViral"
                    elif classification=="3": agent="otherAgent"
                    else: agent="unspecified"
                    base={key:0 for key,_ in SRAG_METRICS}
                    weekly=grouped.setdefault((month,week),{"month":month,"week":week,"code":str(week),"weekName":f"Semana epidemiológica {week:02d}",**base})
                    age=_srag_age_group(row,headers)
                    age_item=age_grouped.setdefault((month,week,age),{"month":month,"week":week,"ageCode":age,"ageName":dict(SRAG_AGE_GROUPS)[age],**base})
                    for item in (weekly,age_item):
                        item["cases"]+=1; item[agent]+=1
                        if row[headers["UTI"]].strip()=="1": item["icu"]+=1
                        if row[headers["EVOLUCAO"]].strip()=="2": item["deaths"]+=1
        result={"fetched_at":time.time(),"updatedAt":updated_at,"sourceUrl":url,"weeks":list(grouped.values()),"ages":list(age_grouped.values()),"scanned":read_count}
        cache_write(target,result,max_bytes=20_000_000,keep=8)
        return result

def predefined_srag_weekly(payload: dict[str,Any], progress=None):
    if progress is None: return _predefined_srag_weekly_impl(payload,None)
    stop=threading.Event(); progress_lock=threading.Lock()
    latest={"percent":5,"stage":"Preparando o arquivo oficial do SIVEP-Gripe"}
    def publish(percent,stage):
        with progress_lock:
            latest["percent"]=percent; latest["stage"]=stage
            progress(percent,stage)
    def heartbeat():
        while not stop.wait(4):
            try:
                with progress_lock: progress(latest["percent"],latest["stage"])
            except Exception: pass
    thread=threading.Thread(target=heartbeat,name="srag-progress-heartbeat",daemon=True)
    thread.start()
    try: return _predefined_srag_weekly_impl(payload,publish)
    finally:
        stop.set(); thread.join(timeout=1)

def _predefined_srag_weekly_impl(payload: dict[str,Any], progress=None):
    year=payload.get("year"); month=payload.get("month"); municipality=str(payload.get("municipalityCode") or "")
    uf=str(payload.get("uf") or "").upper(); view=str(payload.get("view") or "summary")
    if not isinstance(year,int) or not 2025<=year<=date.today().year or not isinstance(month,int) or not 1<=month<=12:
        raise ValueError("Selecione um mês de 2025 em diante para o relatório de SRAG.")
    if uf not in PREDEFINED_UF_CODES or not re.fullmatch(r"\d{6}",municipality) or municipality[:2]!=PREDEFINED_UF_CODES[uf]:
        raise ValueError("Selecione um município de residência válido para o relatório de SRAG.")
    if view not in {"summary","detail","full"}: raise ValueError("Selecione uma visão válida do relatório de SRAG.")
    week=payload.get("weekIndex") if view=="detail" else None
    if view=="detail" and (not isinstance(week,int) or not 1<=week<=53): raise ValueError("Selecione uma semana epidemiológica para detalhar.")
    data=_srag_source(year,municipality,progress)
    if progress: progress(95,"Preparando a evolução semanal da SRAG")
    source=data["ages"] if view in {"detail","full"} else data["weeks"]
    rows=[{**item,"weekName":f"Semana epidemiológica {item['week']:02d}"} for item in source if item["month"]==month and (view!="detail" or item["week"]==week)]
    rows.sort(key=(lambda item:(item["week"],next((index for index,(code,_) in enumerate(SRAG_AGE_GROUPS) if code==item["ageCode"]),99))) if view=="full" else (lambda item:next((index for index,(code,_) in enumerate(SRAG_AGE_GROUPS) if code==item["ageCode"]),99)) if view=="detail" else (lambda item:item["week"]))
    totals={key:sum(item[key] for item in rows) for key,_ in SRAG_METRICS}
    primary={"id":"age" if view=="detail" else "week","label":"FAIXA ETÁRIA" if view=="detail" else "SEMANA EPIDEMIOLÓGICA","kind":"primary","primaryField":"ageName" if view=="detail" else "weekName","sortField":"ageName" if view=="detail" else "week","type":"text","sticky":True}
    columns=[primary,*([{"id":"age","label":"FAIXA ETÁRIA","field":"ageName","sortField":"ageName","type":"text"}] if view=="full" else []),*({"id":key,"label":label,"metricId":key,"type":"number","decimals":0} for key,label in SRAG_METRICS)]
    if view=="summary": columns.append({"id":"detail","label":"DETALHAR","kind":"action","actionLabel":"Detalhar →"})
    municipality_name=_report_label(payload.get("municipalityName") or "")[:100] or f"Município {municipality}"
    notes=[f"Fonte: SIVEP-Gripe, banco público anual de {year}, publicado em {data['updatedAt']}. Recorte por município de residência ({municipality_name}, {uf}); mês e semana do início dos sintomas.",
           "As categorias de agente usam a classificação final do registro. VSR é separado dos outros vírus quando o exame PCR ou antígeno está positivo; coinfecções permanecem no grupo da classificação final. Sem agente definido inclui casos pendentes e não especificados.",
           "UTI e óbitos são contados entre os casos da tabela. Dados recentes podem ser incompletos e são revistos; números não equivalem a internações faturadas no SIH."]
    return {"ok":True,"report":"srag-semanal","view":view,"flatTable":True,"file":"SIVEP-Gripe · CSV oficial","year":year,"month":month,"uf":uf,"state":PREDEFINED_UF_NAMES[uf],"municipality":municipality_name,"municipalityCode":municipality,"updatedAt":data["updatedAt"],"establishmentCode":str(week) if week else None,"establishmentName":f"Semana epidemiológica {week:02d}" if week else None,"rows":rows,"records":totals["cases"],"columns":columns,"metrics":[{"id":key,"label":label.title(),"decimals":0} for key,label in SRAG_METRICS],"kpis":[{"label":"CASOS DE SRAG","value":{"value":totals["cases"]}},{"label":"PASSARAM POR UTI","value":{"value":totals["icu"]}},{"label":"ÓBITOS REGISTRADOS","value":{"value":totals["deaths"]}}],"notes":notes,"emptyStateMessage":f"Não há registros de SRAG com início dos sintomas em {month:02d}/{year} para {municipality_name} na base publicada em {data['updatedAt']}. Isso não confirma ausência de casos.","cachedAt":time.time()}

SISAGUA_FIRST_YEAR=2014
SISAGUA_RAD_PARAMETERS=(("cloro residual livre","freeChlorine","CLORO RESIDUAL LIVRE"),("cloro residual combinado","combinedChlorine","CLORO RESIDUAL COMBINADO"),("dioxido de cloro","chlorineDioxide","DIÓXIDO DE CLORO"))
SISAGUA_SUPPLY_TYPES=(("SAA","saa","SAA · SISTEMA"),("SAC","sac","SAC · SOLUÇÃO COLETIVA"),("SAI","sai","SAI · SOLUÇÃO INDIVIDUAL"),("CARRO-PIPA","truck","CARRO-PIPA"))
SISAGUA_EXCLUDED_MOTIVES={"surto","desastre"}
SISAGUA_COUNT_KEYS=("rad","freeChlorine","combinedChlorine","chlorineDioxide","saa","sac","sai","truck","otherSupply","excluded")

def sisagua_rad_minimum(population: int) -> int:
    """Monthly minimum of RAD analyses (Diretriz Nacional do Plano de Amostragem, 2016, Tabela 1).

    The fractional increments are rounded up: Vitória/ES (355.875 hab.) gives
    20 + 355.875/20.000 = 37,8 → 38 per month, the value printed by the SISAGUA
    report "Cumprimento da Diretriz Nacional - Parâmetros Básicos".
    """
    population=max(0,int(population))
    def ceil_div(value,step): return -(-value//step)
    if population<=5000: return 6
    if population<=10000: return 9
    if population<=50000: return 8+ceil_div(population,7500)
    if population<=200000: return 10+ceil_div(population,10000)
    if population<=500000: return 20+ceil_div(population,20000)
    return 35+ceil_div(population,50000)

def _sisagua_fold(value: Any) -> str:
    text=unicodedata.normalize("NFD",str(value or "")).encode("ascii","ignore").decode("ascii")
    return re.sub(r"\s+"," ",text).strip().casefold()

def _sisagua_archive_download(year: int, progress=None):
    """Fetch the annual SISAGUA vigilância (parâmetros básicos) CSV package from the official open-data host."""
    folder=UPLOADS/".cache"/"sisagua-source"
    folder.mkdir(parents=True,exist_ok=True)
    for old in folder.glob("sisagua-*.part"):
        try:
            if time.time()-old.stat().st_mtime>86400: old.unlink(missing_ok=True)
        except OSError: pass
    url=f"https://{SINAN_DENGUE_ARCHIVE_HOST}/ckan.saude.gov.br/SISAGUA/vigilancia_parametros_basicos_{year}_csv.zip"
    request=urllib.request.Request(url,headers={"User-Agent":"TabulaSUS/1.0","Accept":"application/zip"})
    fd,name=tempfile.mkstemp(prefix="sisagua-",suffix=".part",dir=str(folder)); os.close(fd)
    temp=Path(name)
    limit=768*1024*1024
    try:
        with open_verified_https(request,SINAN_DENGUE_ARCHIVE_HOST,120) as response, temp.open("wb") as output:
            size=int(response.headers.get("Content-Length") or 0)
            modified=response.headers.get("Last-Modified")
            try: updated_at=parsedate_to_datetime(modified).date().isoformat() if modified else date.today().isoformat()
            except (TypeError,ValueError,OverflowError): updated_at=date.today().isoformat()
            if size>limit: raise ValueError("O arquivo anual do SISAGUA ultrapassa o limite seguro de download.")
            if shutil.disk_usage(folder).free<(size or 256*1024*1024)*6+64*1024*1024: raise ValueError("Espaço insuficiente para baixar e ler o SISAGUA.")
            received=0
            while True:
                chunk=response.read(1024*1024)
                if not chunk: break
                received+=len(chunk)
                if received>limit or (size and received>size): raise ValueError("O download do SISAGUA excedeu o tamanho esperado.")
                output.write(chunk)
                if progress: progress(min(40,5+int(35*received/max(size,received))),f"Baixando SISAGUA {year} · {received/1048576:.0f} MB"+(f" de {size/1048576:.0f} MB" if size else ""))
        if size and received!=size: raise ValueError("O download do SISAGUA terminou incompleto.")
        result=temp
        temp=None
        return result,updated_at
    except urllib.error.HTTPError as exc:
        if exc.code in {403,404}: raise ValueError(f"O arquivo oficial do SISAGUA de {year} ainda não foi publicado.") from exc
        raise ValueError(f"O servidor oficial do SISAGUA respondeu com HTTP {exc.code}.") from exc
    except (OSError,TimeoutError,urllib.error.URLError) as exc:
        raise ValueError(f"Não foi possível baixar o arquivo oficial do SISAGUA: {exc}") from exc
    finally:
        if temp is not None: temp.unlink(missing_ok=True)

def _sisagua_cache(year: int, uf: str):
    return cache_target("sisagua_rad",{"version":1,"year":year,"uf":uf})

def _sisagua_source(year: int, uf: str, progress=None):
    """Aggregate RAD analyses of one annual SISAGUA file by municipality, month and supply solution.

    The national file (≈1 GB of CSV) is read once; aggregates for every UF are
    cached so other states and municipalities open instantly afterwards.
    """
    ttl=24*3600 if year>=date.today().year-1 else 30*86400
    target=_sisagua_cache(year,uf)
    cached=cache_read(target)
    if isinstance(cached,dict) and isinstance(cached.get("municipalities"),dict) and time.time()-float(cached.get("fetched_at",0))<ttl:
        return cached
    folder=UPLOADS/".cache"/"sisagua-source"
    folder.mkdir(parents=True,exist_ok=True)
    with interprocess_lock(folder/f"sisagua-{year}.lock"):
        cached=cache_read(target)
        if isinstance(cached,dict) and isinstance(cached.get("municipalities"),dict) and time.time()-float(cached.get("fetched_at",0))<ttl:
            return cached
        if progress: progress(5,f"Baixando o arquivo anual de vigilância do SISAGUA {year}")
        try: archive,updated_at=_sisagua_archive_download(year,progress)
        except (OSError,ValueError,TimeoutError):
            if isinstance(cached,dict) and isinstance(cached.get("municipalities"),dict):
                cached["stale"]=True
                return cached
            raise
        try:
            by_uf: dict[str,dict[str,Any]]={}
            parameters={folded:key for folded,key,_ in SISAGUA_RAD_PARAMETERS}
            supplies={code:key for code,key,_ in SISAGUA_SUPPLY_TYPES}
            try: bundle=zipfile.ZipFile(archive)
            except zipfile.BadZipFile as exc: raise ValueError("O pacote oficial do SISAGUA está corrompido.") from exc
            with bundle:
                members=[item for item in bundle.infolist() if not item.is_dir() and item.filename.lower().endswith(".csv")]
                if len(members)!=1 or not 0<members[0].file_size<=6*1024*1024*1024: raise ValueError("O pacote oficial do SISAGUA não contém o CSV esperado.")
                member=members[0]
                with bundle.open(member) as raw:
                    stream=io.TextIOWrapper(raw,encoding="latin-1",errors="replace",newline="")
                    reader=csv.reader(stream,delimiter=";")
                    headers={name.strip().strip('"').upper():index for index,name in enumerate(next(reader,[]))}
                    needed={"SG_UF","CO_MUNICIPIO_IBGE","NO_MUNICIPIO","NU_MES","TP_MOTIVO_COLETA","TP_ABASTECIMENTO","NU_SOLUCAO_ABASTECIMENTO","NO_SOLUCAO_ABASTECIMENTO","PARAMETRO"}
                    if not needed.issubset(headers): raise ValueError("O arquivo oficial do SISAGUA não contém os campos necessários ao relatório.")
                    width=max(headers[name] for name in needed)+1
                    position={name:headers[name] for name in needed}
                    read_count=0; parameter_cache: dict[str,str|None]={}; motive_cache: dict[str,bool]={}
                    for row in reader:
                        read_count+=1
                        if read_count%50000==0 and progress:
                            try: done=raw.tell()
                            except (OSError,ValueError): done=0
                            percent=40+int(52*min(1,done/member.file_size)) if done else 40
                            progress(min(92,percent),f"Lendo análises do SISAGUA · {read_count:,} registros".replace(",","."))
                        if len(row)<width: continue
                        raw_parameter=row[position["PARAMETRO"]]
                        if raw_parameter not in parameter_cache: parameter_cache[raw_parameter]=parameters.get(_sisagua_fold(raw_parameter).split(" (")[0])
                        parameter=parameter_cache[raw_parameter]
                        if not parameter: continue
                        row_uf=row[position["SG_UF"]].strip().upper()
                        municipality=re.sub(r"\D","",row[position["CO_MUNICIPIO_IBGE"]])[:6]
                        raw_month=row[position["NU_MES"]].strip()
                        if row_uf not in PREDEFINED_UF_CODES or len(municipality)!=6 or not raw_month.isdigit() or not 1<=int(raw_month)<=12: continue
                        month=str(int(raw_month))
                        state=by_uf.setdefault(row_uf,{})
                        place=state.setdefault(municipality,{"name":_report_label(row[position["NO_MUNICIPIO"]]),"months":{}})
                        monthly=place["months"].setdefault(month,{"counts":{key:0 for key in SISAGUA_COUNT_KEYS},"solutions":{}})
                        supply_code=row[position["TP_ABASTECIMENTO"]].strip().upper()
                        solution_code=row[position["NU_SOLUCAO_ABASTECIMENTO"]].strip()[:40] or "—"
                        solution_key=f"{supply_code}|{solution_code}"
                        solution=monthly["solutions"].setdefault(solution_key,{"supply":supply_code or "NÃO INFORMADO","code":solution_code,"name":_report_label(row[position["NO_SOLUCAO_ABASTECIMENTO"]])[:160] or "Solução não informada",**{key:0 for key in ("rad","freeChlorine","combinedChlorine","chlorineDioxide","excluded")}})
                        raw_motive=row[position["TP_MOTIVO_COLETA"]]
                        if raw_motive not in motive_cache: motive_cache[raw_motive]=_sisagua_fold(raw_motive) in SISAGUA_EXCLUDED_MOTIVES
                        if motive_cache[raw_motive]:
                            monthly["counts"]["excluded"]+=1; solution["excluded"]+=1
                            continue
                        counts=monthly["counts"]
                        for item in (counts,solution):
                            item["rad"]+=1; item[parameter]+=1
                        counts[supplies.get(supply_code,"otherSupply")]+=1
            fetched_at=time.time()
            if progress: progress(94,"Salvando os totais do SISAGUA neste computador")
            for state_code in PREDEFINED_UF_CODES:
                cache_write(_sisagua_cache(year,state_code),{"fetched_at":fetched_at,"updatedAt":updated_at,"year":year,"uf":state_code,"municipalities":by_uf.get(state_code,{}),"scanned":read_count},max_bytes=60_000_000,keep=200)
        finally:
            archive.unlink(missing_ok=True)
        result=cache_read(target)
        if not isinstance(result,dict): raise ValueError("Não foi possível salvar os totais do SISAGUA neste computador.")
        return result

def _sisagua_population(uf: str, year: int):
    """Resident population (IBGE) of every municipality of a UF, picking the latest year up to the report year."""
    target=cache_target("sisagua_population",{"version":1,"uf":uf})
    cached=cache_read(target)
    if not (isinstance(cached,dict) and isinstance(cached.get("series"),dict) and time.time()-float(cached.get("fetched_at",0))<30*86400):
        state=PREDEFINED_UF_CODES[uf]
        series: dict[str,dict[str,int]]={}
        def collect(data, source):
            for block in data if isinstance(data,list) else []:
                for result in block.get("resultados") or []:
                    for item in result.get("series") or []:
                        code=str((item.get("localidade") or {}).get("id") or "")[:6]
                        if not re.fullmatch(r"\d{6}",code): continue
                        for period,value in (item.get("serie") or {}).items():
                            if str(value).isdigit() and str(period).isdigit(): series.setdefault(code,{})[str(period)]=int(value)
        try:
            periods=_sinan_json_request("https://servicodados.ibge.gov.br/api/v3/agregados/6579/periodos","servicodados.ibge.gov.br",timeout=25,max_bytes=1_000_000)
            wanted=[str(item.get("id")) for item in periods if isinstance(item,dict) and str(item.get("id","")).isdigit() and int(item["id"])>=SISAGUA_FIRST_YEAR-1]
            if wanted:
                collect(_sinan_json_request(f"https://servicodados.ibge.gov.br/api/v3/agregados/6579/periodos/{'|'.join(wanted)}/variaveis/9324?localidades=N6[N3[{state}]]","servicodados.ibge.gov.br",timeout=35,max_bytes=16_000_000),"estimate")
            census=_sinan_json_request(f"https://servicodados.ibge.gov.br/api/v3/agregados/4709/periodos/2022/variaveis/93?localidades=N6[N3[{state}]]","servicodados.ibge.gov.br",timeout=35,max_bytes=8_000_000)
            for block in census if isinstance(census,list) else []:
                for result in block.get("resultados") or []:
                    for item in result.get("series") or []:
                        code=str((item.get("localidade") or {}).get("id") or "")[:6]
                        value=str((item.get("serie") or {}).get("2022") or "")
                        if re.fullmatch(r"\d{6}",code) and value.isdigit(): series.setdefault(code,{})["2022"]=int(value)
        except Exception:
            if isinstance(cached,dict) and isinstance(cached.get("series"),dict): series=cached["series"]
            else: raise ValueError("Não foi possível consultar a população do IBGE para calcular o mínimo da diretriz.")
        if not series: raise ValueError("O IBGE não retornou a população dos municípios desta UF.")
        cached={"fetched_at":time.time(),"series":series}
        cache_write(target,cached,max_bytes=4_000_000,keep=40)
    return cached["series"]

def _sisagua_population_for(series: dict[str,dict[str,int]], municipality: str, year: int):
    values=series.get(municipality) or {}
    eligible=[int(period) for period in values if int(period)<=year]
    chosen=max(eligible) if eligible else (min(int(period) for period in values) if values else None)
    if chosen is None: return None,None,""
    return values[str(chosen)],chosen,("Censo 2022" if chosen==2022 else f"estimativa {chosen}")

def predefined_sisagua_rad(payload: dict[str,Any], progress=None):
    if progress is None: return _predefined_sisagua_rad_impl(payload,None)
    stop=threading.Event(); progress_lock=threading.Lock()
    latest={"percent":5,"stage":"Preparando o arquivo oficial do SISAGUA"}
    def publish(percent,stage):
        with progress_lock:
            latest["percent"]=percent; latest["stage"]=stage
            progress(percent,stage)
    def heartbeat():
        while not stop.wait(4):
            try:
                with progress_lock: progress(latest["percent"],latest["stage"])
            except Exception: pass
    thread=threading.Thread(target=heartbeat,name="sisagua-progress-heartbeat",daemon=True)
    thread.start()
    try: return _predefined_sisagua_rad_impl(payload,publish)
    finally:
        stop.set(); thread.join(timeout=1)

def _predefined_sisagua_rad_impl(payload: dict[str,Any], progress=None):
    """PQA-VS indicator: RAD analyses by the water-quality surveillance over the national-guideline minimum."""
    year=payload.get("year"); month=payload.get("month"); municipality=str(payload.get("municipalityCode") or "")
    uf=str(payload.get("uf") or "").upper(); view=str(payload.get("view") or "summary")
    if not isinstance(year,int) or not SISAGUA_FIRST_YEAR<=year<=date.today().year or not isinstance(month,int) or not 1<=month<=12:
        raise ValueError(f"Selecione um mês de {SISAGUA_FIRST_YEAR} em diante para o relatório do SISAGUA.")
    if uf not in PREDEFINED_UF_CODES or not re.fullmatch(r"\d{6}",municipality) or municipality[:2]!=PREDEFINED_UF_CODES[uf]:
        raise ValueError("Selecione um município válido para o relatório do SISAGUA.")
    if view not in {"summary","detail"}: raise ValueError("Selecione uma visão válida do relatório do SISAGUA.")
    data=_sisagua_source(year,uf,progress)
    if progress: progress(96,"Calculando o mínimo da Diretriz Nacional")
    place=(data.get("municipalities") or {}).get(municipality) or {}
    municipality_name=_report_label(payload.get("municipalityName") or "")[:100] or _report_label(place.get("name") or "") or f"Município {municipality}"
    population,population_year,population_source=_sisagua_population_for(_sisagua_population(uf,year),municipality,year)
    if population is None: raise ValueError(f"O IBGE não informou a população de {municipality_name}; o mínimo da diretriz não pode ser calculado.")
    minimum=sisagua_rad_minimum(population)
    monthly=(place.get("months") or {}).get(str(month)) or {"counts":{},"solutions":{}}
    counts={key:int((monthly.get("counts") or {}).get(key) or 0) for key in SISAGUA_COUNT_KEYS}
    compliance=round(100*counts["rad"]/minimum,1) if minimum else None
    period=f"{month:02d}/{year}"
    common_notes=[
        f"Fonte: SISAGUA · Vigilância · Parâmetros básicos, arquivo público anual de {year} publicado em {data.get('updatedAt') or 'data não informada'} no Portal de Dados Abertos do SUS.",
        "Numerador: análises de residual de agente desinfetante (RAD) registradas pela vigilância — soma de cloro residual livre, cloro residual combinado e dióxido de cloro —, pelo município e mês da coleta, nas formas SAA, SAC, SAI e carro-pipa. Coletas com motivo surto ou desastre não entram na contagem, como no relatório oficial do SISAGUA.",
        f"Denominador: mínimo mensal da Diretriz Nacional do Plano de Amostragem da Vigilância da Qualidade da Água (2016, Tabela 1), calculado com a população total do IBGE ({population_source}: {population:,} hab.) e com arredondamento para cima. Fator de multiplicação: 100.".replace(",","."),
        "Dados recentes podem mudar enquanto os municípios ainda registram análises no SISAGUA. Para o resultado anual, selecione os 12 meses: o percentual do período usa o total analisado sobre a soma dos mínimos mensais."
    ]
    if data.get("stale"): common_notes.append("Não foi possível atualizar o arquivo oficial agora; o relatório usa a última leitura salva neste computador.")
    kpis=[{"label":"ANÁLISES RAD","value":{"value":counts["rad"]}},{"label":"MÍNIMO DA DIRETRIZ","value":{"value":minimum}},{"label":"% DO MÍNIMO","value":{"value":compliance,"decimals":1,"suffix":"%"} if compliance is not None else {"text":"—"}},{"label":f"POPULAÇÃO · {population_source.upper()}","value":{"value":population}}]
    base={"ok":True,"report":"sisagua-residual-desinfetante","flatTable":True,"file":"SISAGUA · CSV oficial","year":year,"month":month,"uf":uf,"state":PREDEFINED_UF_NAMES[uf],"municipality":municipality_name,"municipalityCode":municipality,"updatedAt":data.get("updatedAt"),"population":population,"populationYear":population_year,"populationSource":population_source,"minimum":minimum,"kpis":kpis,"cachedAt":time.time()}
    if view=="detail":
        rows=[]
        for solution in (monthly.get("solutions") or {}).values():
            if not solution.get("rad") and not solution.get("excluded"): continue
            supply=str(solution.get("supply") or "")
            rows.append({"code":str(month),"supply":next((label for code,_,label in SISAGUA_SUPPLY_TYPES if code==supply),supply or "Não informado"),"solutionCode":solution.get("code") or "—","solutionName":solution.get("name") or "Solução não informada",**{key:int(solution.get(key) or 0) for key in ("rad","freeChlorine","combinedChlorine","chlorineDioxide","excluded")}})
        rows.sort(key=lambda item:(-item["rad"],item["supply"],item["solutionName"]))
        metric_items=[("rad","ANÁLISES RAD"),*((key,label) for _,key,label in SISAGUA_RAD_PARAMETERS),("excluded","SURTO/DESASTRE · FORA DA CONTA")]
        columns=[{"id":"solution","label":"SOLUÇÃO DE ABASTECIMENTO","kind":"primary","primaryField":"solutionName","secondaryField":"solutionCode","filterFields":["solutionName","solutionCode"],"sortField":"solutionName","type":"text","sticky":True},{"id":"supply","label":"FORMA DE ABASTECIMENTO","field":"supply","type":"text"},*({"id":key,"label":label,"metricId":key,"type":"number","decimals":0} for key,label in metric_items)]
        return {**base,"view":"detail","establishmentCode":str(month),"establishmentName":period,"rows":rows,"records":counts["rad"],"columns":columns,"metrics":[{"id":key,"label":label.title(),"decimals":0} for key,label in metric_items],"notes":[f"Detalhe de {period}: cada linha é um sistema ou solução alternativa de abastecimento com análise RAD registrada pela vigilância.",*common_notes],"emptyStateMessage":f"Não há análises RAD da vigilância registradas para {municipality_name} em {period} no arquivo publicado em {data.get('updatedAt')}."}
    month_names=("Janeiro","Fevereiro","Março","Abril","Maio","Junho","Julho","Agosto","Setembro","Outubro","Novembro","Dezembro")
    row={"code":str(month),"monthName":month_names[month-1],"period":period,"municipalityName":municipality_name,"municipalityCode":municipality,"population":population,"minimum":minimum,"compliance":compliance,**counts}
    metric_items=[("minimum","MÍNIMO DA DIRETRIZ"),("rad","ANÁLISES RAD"),*((key,label) for _,key,label in SISAGUA_RAD_PARAMETERS),*((key,label) for _,key,label in SISAGUA_SUPPLY_TYPES),("excluded","SURTO/DESASTRE · FORA DA CONTA")]
    columns=[{"id":"month","label":"MÊS DA COLETA","kind":"primary","primaryField":"monthName","secondaryField":"period","filterFields":["monthName","period"],"sortField":"code","type":"text","sticky":True},{"id":"population","label":f"POPULAÇÃO · {population_source.upper()}","field":"population","type":"number","decimals":0},*({"id":key,"label":label,"metricId":key,"type":"number","decimals":0} for key,label in metric_items[:2]),{"id":"compliance","label":"% DO MÍNIMO","field":"compliance","type":"percent","decimals":1},*({"id":key,"label":label,"metricId":key,"type":"number","decimals":0} for key,label in metric_items[2:]),{"id":"detail","label":"DETALHAR","kind":"action","actionLabel":"Sistemas →"}]
    if counts["otherSupply"]: common_notes.append(f"{counts['otherSupply']} análise(s) com forma de abastecimento não reconhecida entram no total RAD, mas não nas colunas por forma.")
    return {**base,"view":"summary","rows":[row],"records":counts["rad"],"columns":columns,"metrics":[{"id":key,"label":label.title(),"decimals":0} for key,label in metric_items],"notes":common_notes,"emptyStateMessage":""}

# ---------------------------------------------------------------------------
# PQA-VS · indicadores calculados com as bases públicas do SINAN
# Regras: Portaria GM/MS nº 6.878/2025, Anexo II (fichas de qualificação).
# ---------------------------------------------------------------------------
SINAN_DBC_DIR="/dissemin/publicos/SINAN/DADOS"
# National files kept outside the SINAN folder but with the same FINAIS/PRELIM layout.
SINAN_DBC_DIRS={"DCCR":"/dissemin/publicos/ESUSNOTIFICA/DADOS"}
# National SIM files (DOMATaa, DOFETaa, DOINFaa): different folders and no "BR" in the name.
SIM_DBC_STAGE_DIRS={"FINAIS":"/dissemin/publicos/SIM/CID10/DOFET","PRELIM":"/dissemin/publicos/SIM/PRELIM/DOFET"}
SIM_DBC_PREFIXES={"DOMAT","DOFET","DOINF"}

def _national_dbc_name(prefix: str, year: int) -> str:
    return f"{prefix}{year%100:02d}" if prefix in SIM_DBC_PREFIXES else f"{prefix}BR{year%100:02d}"
PQAVS_FIRST_YEAR=2017
PQAVS_REPORTS={
    "pqavs-obitos-arboviroses":{"number":8,"label":"óbitos suspeitos de dengue e chikungunya encerrados em até 60 dias","goal":"75%","goalValue":75},
    "pqavs-contatos-hanseniase":{"number":9,"label":"contatos examinados de casos novos de hanseníase","goal":"≥ 82%","goalValue":82},
    "pqavs-contatos-tuberculose":{"number":10,"label":"contatos examinados de casos novos de TB pulmonar com confirmação laboratorial","goal":"70%","goalValue":70},
    "pqavs-sifilis-congenita":{"number":11,"label":"sífilis congênita em relação à sífilis em gestantes","goal":"redução de 1 ponto percentual sobre o ano base (ou manter 0%)","goalValue":None},
    "pqavs-violencia-raca-cor":{"number":14,"label":"notificações de violência com raça/cor válida","goal":"95%","goalValue":95},
}
PQAVS_MONTHS=("Janeiro","Fevereiro","Março","Abril","Maio","Junho","Julho","Agosto","Setembro","Outubro","Novembro","Dezembro")

def _pqavs_date(value: Any):
    raw=re.sub(r"\D","",str(value or ""))[:8]
    if len(raw)!=8: return None
    try: return date(int(raw[:4]),int(raw[4:6]),int(raw[6:8]))
    except ValueError: return None

def _pqavs_municipality(value: Any) -> str:
    code=re.sub(r"\D","",_sinan_code(value))[:6]
    return code if len(code)==6 and code[:2] in PREDEFINED_UF_CODES.values() else ""

def _pqavs_int(value: Any) -> int:
    raw=re.sub(r"\D","",_sinan_code(value))
    return min(int(raw),999) if raw else 0

def _pqavs_year(value: Any) -> int:
    raw=re.sub(r"\D","",_sinan_code(value))[:4]
    return int(raw) if len(raw)==4 else 0

def _sinan_ftp_download(remote: str, destination: Path) -> bool:
    """FTP fallback for networks where the HTTPS portal is unavailable. Returns False when the file does not exist."""
    from ftplib import error_perm
    ftp=FTP("ftp.datasus.gov.br",timeout=30)
    try:
        ftp.login(); ftp.set_pasv(True)
        try: size=ftp.size(remote)
        except error_perm: return False
        if size is None or not 0<size<=1024*1024*1024: raise ValueError("O arquivo do SINAN no FTP tem tamanho inválido.")
        with destination.open("wb") as output: ftp.retrbinary("RETR "+remote,output.write,blocksize=1024*1024)
        if destination.stat().st_size!=size: raise ValueError("O arquivo do SINAN chegou incompleto pelo FTP.")
        return True
    finally:
        try: ftp.close()
        except OSError: pass

def _sinan_dbc_download(prefix: str, year: int, progress=None):
    """Download the national SINAN DBC of one disease and year, preferring the closed (FINAIS) base."""
    name=_national_dbc_name(prefix,year)+".dbc"
    folder=UPLOADS/".cache"/"sinan-dbc"
    folder.mkdir(parents=True,exist_ok=True)
    for old in folder.glob("sinan-*.part"):
        try:
            if time.time()-old.stat().st_mtime>86400: old.unlink(missing_ok=True)
        except OSError: pass
    failures=[]
    for stage in ("FINAIS","PRELIM"):
        remote=f"{SIM_DBC_STAGE_DIRS[stage]}/{name}" if prefix in SIM_DBC_PREFIXES else f"{SINAN_DBC_DIRS.get(prefix,SINAN_DBC_DIR)}/{stage}/{name}"
        fd,temp_name=tempfile.mkstemp(prefix="sinan-",suffix=".part",dir=str(folder)); os.close(fd)
        temp=Path(temp_name)
        def report(done,total):
            if progress: progress(8,f"Baixando {name} ({'base final' if stage=='FINAIS' else 'base preliminar'}) · {done/1048576:.1f} MB"+(f" de {total/1048576:.1f} MB" if total else ""))
        try:
            if progress: progress(8,f"Solicitando {name} ao DATASUS ({'base final' if stage=='FINAIS' else 'base preliminar'}) · o portal prepara o arquivo antes de enviar")
            portal_download_file(remote,name,temp,report)
            return temp,stage
        except urllib.error.HTTPError as exc:
            temp.unlink(missing_ok=True)
            if exc.code==404: continue
            failures.append(exc)
        except Exception as exc:
            temp.unlink(missing_ok=True)
            failures.append(exc)
        try:
            if progress: progress(8,f"Baixando {name} pelo FTP do DATASUS")
            if _sinan_ftp_download(remote,temp): return temp,stage
            temp.unlink(missing_ok=True)
        except Exception as exc:
            temp.unlink(missing_ok=True)
            failures.append(exc)
    if failures: raise ValueError(f"Não foi possível baixar {name} do DATASUS: {failures[-1]}")
    return None,None

SINAN_WORKHEALTH_REPORT_ID="sinan-saude-trabalhador"
SINAN_WORKHEALTH_AGRAVOS={
    "ACGR":"Acidente de trabalho grave",
    "ACBI":"Acidente de trabalho com exposição a material biológico",
    "CANC":"Câncer relacionado ao trabalho",
    "DERM":"Dermatoses ocupacionais",
    "PAIR":"Perda auditiva induzida por ruído (PAIR) relacionada ao trabalho",
    "PNEU":"Pneumoconiose relacionada ao trabalho",
    "MENT":"Transtornos mentais relacionados ao trabalho",
    "LERD":"LER/DORT relacionadas ao trabalho",
    "IEXO":"Intoxicação exógena relacionada ao trabalho",
}
SINAN_WORKHEALTH_DIMENSIONS=(
    ("sex","Sexo",("CS_SEXO",)),
    ("age","Faixa etária",("NU_IDADE_N",)),
    ("race","Raça/cor",("CS_RACA",)),
    ("residence","Município de residência",("ID_MN_RESI",)),
    ("occupation","Ocupação · CBO",("ID_OCUPA_N",)),
    ("employment","Situação de trabalho",("SIT_TRAB",)),
    ("workExperience","Tempo de trabalho na ocupação",("NUTEMPO","TPTEMPO")),
    ("economicActivity","Atividade econômica · CNAE",("CNAE",)),
    ("accidentLocation","Local do acidente",("LOCAL_ACID",)),
    ("outcome","Evolução do caso",("EVOLUCAO",)),
    ("workLeave","Afastamento do trabalho",("AFASTAMENT",)),
    ("regime","Regime de tratamento",("REGIME",)),
    ("conduct","Conduta",("CONDUTA",)),
    ("cat","Comunicação de Acidente de Trabalho · CAT",("CAT",)),
)
SINAN_WORKHEALTH_EXTRA_DIMENSIONS={
    "LERD":(
        ("diagnosis","Diagnóstico específico de LER/DORT",("DIAG_ESP",)),
        ("symptomSensitivity","Alteração de sensibilidade",("SENSIBILI",)),
        ("movementLimitation","Limitação de movimento",("LIMITA_MOV",)),
        ("muscleAlteration","Alteração muscular",("MUSCULAR",)),
        ("movementReduction","Diminuição do movimento",("MENOS_MOV",)),
        ("inflammatorySigns","Sinais flogísticos",("FLOGISTICO",)),
        ("pain","Dor",("DOR",)),
        ("otherSymptoms","Outros sinais e sintomas",("OUTRO_SIN",)),
        ("taskLimitation","Limitação para tarefas",("TAREFAS",)),
        ("repetitiveWork","Movimentos repetitivos no trabalho",("REPETITIVO",)),
        ("workBreaks","Pausas para descanso",("HA_PAUSA",)),
        ("longWorkday","Jornada diária superior a seis horas",("MAIS_6HS",)),
        ("stressfulEnvironment","Ambiente de trabalho estressante",("STRESS",)),
        ("productionIncentive","Prêmios ou incentivos por produção",("PREMIOS",)),
        ("riskExposureTime","Tempo de exposição ao agente de risco",("NUTEMPORIS","TPTEMPORIS")),
        ("associatedTuberculosis","Tuberculose associada",("TUBE",)),
        ("associatedDiabetes","Diabetes associada",("DIABETES",)),
        ("associatedAsthma","Asma associada",("ASMA",)),
        ("associatedLeprosy","Hanseníase associada",("HANSENIASE",)),
        ("associatedMentalHealth","Transtorno mental associado",("MENTAL",)),
        ("associatedHypertension","Hipertensão associada",("HIPERTEN",)),
        ("otherWorkersAffected","Outros trabalhadores com a mesma doença",("TRAB_DOE",)),
        ("workLeave","Afastamento para tratamento",("AFASTAMENT",)),
        ("leaveDuration","Tempo de afastamento",("NU_AFAST","TP_AFAST")),
        ("leaveOutcome","Evolução durante afastamento",("EVOL_AFAST",)),
        ("riskRemoval","Afastamento do agente de risco",("AFAST_RISC",)),
        ("personalProtection","Adoção de proteção individual",("INDIVIDUAL",)),
        ("workOrganizationChange","Mudança na organização do trabalho",("MUDA_TRAB",)),
        ("collectiveProtection","Adoção de proteção coletiva",("COLETIVA",)),
        ("workplaceRemoval","Afastamento do local de trabalho",("AFAST_TRAB",)),
        ("otherConduct","Outras condutas",("CONDUTA",)),
    ),
    "IEXO":(
        ("workExposureLocation","Local de exposição",("LOC_EXPO",)),
        ("toxicAgent","Agente tóxico",("AGENTE_TOX",)),
        ("otherExposureLocation","Outro local de exposição · especificação",("LOC_EXP_DE",)),
        ("toxicAgentDetail","Agente tóxico · detalhe",("AGENTE_1",)),
        ("toxicAgentDetail2","Agente tóxico · detalhe 2",("AGENTE_2",)),
        ("toxicAgentDetail3","Agente tóxico · detalhe 3",("AGENTE_3",)),
        ("activeIngredient","Princípio ativo",("P_ATIVO_1",)),
        ("activeIngredient2","Princípio ativo 2",("P_ATIVO_2",)),
        ("activeIngredient3","Princípio ativo 3",("P_ATIVO_3",)),
        ("productUse","Uso do produto",("UTILIZACAO",)),
        ("workActivity","Atividade no trabalho",("ATIVIDA_1",)),
        ("workActivity2","Atividade no trabalho · opção 2",("ATIVIDA_2",)),
        ("workActivity3","Atividade no trabalho · opção 3",("ATIVIDA_3",)),
        ("exposureRoute","Via de exposição",("VIA_1",)),
        ("exposureRoute2","Via de exposição · opção 2",("VIA_2",)),
        ("exposureRoute3","Via de exposição · opção 3",("VIA_3",)),
        ("exposureCircumstance","Circunstância da exposição",("CIRCUNSTAN",)),
        ("otherExposureCircumstance","Outra circunstância · especificação",("CIRCUN_DES",)),
        ("exposureType","Tipo de exposição",("TPEXP",)),
        ("hospitalization","Houve hospitalização",("HOSPITAL",)),
        ("caseClassification","Classificação final",("CLASSI_FIN",)),
        ("confirmedDiagnosis","Diagnóstico confirmado",("DIAG_CONF",)),
        ("employerUf","UF do empregador",("UF_EMP",)),
        ("employerMunicipality","Município do empregador",("MUN_EMP",)),
    ),
    "ACGR":(
        ("employerUf","UF do empregador",("UF_EMP",)),
        ("employerMunicipality","Município do empregador",("MUN_EMP",)),
        ("accidentCause","Causa do acidente · CID-10",("CID_ACID",)),
        ("injuryDiagnosis","Diagnóstico da lesão · CID-10",("CID_LESAO",)),
        ("otherWorkers","Outros trabalhadores atingidos",("MAIS_TRAB",)),
        ("medicalCare","Atendimento médico",("ATENDE_MED",)),
        ("affectedBodyPart1","Parte do corpo atingida · 1",("PART_CORP1",)),
        ("affectedBodyPart2","Parte do corpo atingida · 2",("PART_CORP2",)),
        ("affectedBodyPart3","Parte do corpo atingida · 3",("PART_CORP3",)),
        ("outsourcedEmployer","Empregador terceirizado",("TERCEIRIZA",)),
    ),
    "ACBI":(
        ("employerUf","UF do empregador",("UF_EMP",)),
        ("employerMunicipality","Município do empregador",("MUN_EMP",)),
        ("workAgent","Agente do acidente",("AGENTE",)),
        ("exposurePercutaneous","Exposição percutânea",("PERCUTANEA",)),
        ("exposureMucosa","Exposição em mucosa",("MUCOSA",)),
        ("exposureIntactSkin","Exposição em pele íntegra",("PELE_INTEG",)),
        ("exposureNonIntactSkin","Exposição em pele não íntegra",("PELE_NAO_I",)),
        ("exposureOther","Outro tipo de exposição",("OUTRO_EXP",)),
        ("organicMaterial","Material orgânico",("MAT_ORG",)),
        ("circumstance","Circunstância do acidente",("TIPO_ACID",)),
        ("vaccination","Vacinação contra hepatite B",("VACINA",)),
        ("sourceKnown","Paciente-fonte conhecido",("FONTE",)),
        ("epiGloves","Uso de luvas",("LUVA",)),
        ("epiGown","Uso de avental",("AVENTAL",)),
        ("epiGlasses","Uso de óculos de proteção",("OCULOS",)),
        ("epiMask","Uso de máscara",("MASCARA",)),
        ("epiFaceProtection","Uso de proteção facial",("FACIAL",)),
        ("epiBoots","Uso de botas",("BOTA",)),
        ("workerTestHiv","Exame do trabalhador · anti-HIV",("ANTI_HIV",)),
        ("workerTestHbsAg","Exame do trabalhador · HBsAg",("HBSAG",)),
        ("workerTestAntiHbs","Exame do trabalhador · anti-HBs",("ANTI_HBS",)),
        ("workerTestAntiHcv","Exame do trabalhador · anti-HCV",("ANTI_HCV",)),
        ("conductNoProphylaxis","Conduta: sem indicação de quimioprofilaxia",("SEM_QUIMIO",)),
        ("conductDeclinedProphylaxis","Conduta: recusou quimioprofilaxia",("RECUSA_QUI",)),
        ("conductAzt3tc","Conduta: AZT + 3TC",("AZT3TC",)),
        ("conductAzt3tcIndinavir","Conduta: AZT + 3TC + indinavir",("AZT3TC_IND",)),
        ("conductAzt3tcNelfinavir","Conduta: AZT + 3TC + nelfinavir",("AZT3TC_NFV",)),
        ("conductOtherArv","Conduta: outro esquema antirretroviral",("OUTRO_ARV",)),
        ("conductHepatitisBVaccine","Conduta: vacina contra hepatite B",("VAC_HEP_B",)),
        ("conductImmunoglobulin","Conduta: imunoglobulina contra hepatite B",("IMU_HEP_B",)),
        ("sourceTestHbsAg","Exame do paciente-fonte · HBsAg",("FO_HBSAG",)),
        ("sourceTestHiv","Exame do paciente-fonte · anti-HIV",("FO_ANT_HIV",)),
        ("sourceTestAntiHbc","Exame do paciente-fonte · anti-HBc",("FO_ANT_HBC",)),
        ("sourceTestAntiHcv","Exame do paciente-fonte · anti-HCV",("FO_ANT_HCV",)),
    ),
}
def _sinan_workhealth_dimensions(prefix: str):
    dimensions=list(SINAN_WORKHEALTH_DIMENSIONS)
    if prefix=="ACGR":
        dimensions.append(("accidentType","Tipo de acidente",("TIPO_ACID",)))
    return dimensions+list(SINAN_WORKHEALTH_EXTRA_DIMENSIONS.get(prefix,()))

def _sinan_workhealth_age(value: Any) -> str:
    raw=re.sub(r"\D","",str(value or ""))
    if len(raw)!=3 or raw[0] not in {"1","2","3","4"}: return "unknown"
    unit,amount=raw[0],int(raw[1:])
    if unit in {"1","2","3"}: return "under1"
    if amount==0: return "under1"
    if amount<18: return "1-17"
    if amount<30: return "18-29"
    if amount<40: return "30-39"
    if amount<50: return "40-49"
    if amount<60: return "50-59"
    return "60plus"

def _sinan_workhealth_category(dimension: str, raw: Any) -> str:
    if dimension in {"workExperience","riskExposureTime","leaveDuration"}:
        if not isinstance(raw,(tuple,list)) or len(raw)<2: return "unknown"
        amount=re.sub(r"\D","",_sinan_code(raw[0]))
        unit=_sinan_code(raw[1]).strip().upper()
        unit_names={"1":"hora","2":"dia","3":"mês","4":"ano","H":"hora","D":"dia","M":"mês","A":"ano"}
        if not amount or unit not in unit_names: return "unknown"
        value=int(amount)
        if value in {0,99,999}: return "unknown"
        unit_name=unit_names[unit]
        plural={"hora":"horas","dia":"dias","mês":"meses","ano":"anos"}
        return f"{value} {unit_name if value==1 else plural[unit_name]}"
    code=_sinan_code(raw).strip().upper()
    if not code or code in {"0","9","99","999","9999","99999","999999","9999999"} or re.fullmatch(r"0+",code): return "unknown"
    if dimension=="sex": return {"M":"1","F":"2"}.get(code,code if code in {"1","2"} else "unknown")
    if dimension=="age": return _sinan_workhealth_age(code)
    if dimension=="race": return code if code in {"1","2","3","4","5"} else "unknown"
    if dimension=="residence": return _pqavs_municipality(code) or "unknown"
    if dimension=="occupation": return code if re.fullmatch(r"\d{6}",code) else "unknown"
    if dimension=="economicActivity": return re.sub(r"[^A-Z0-9]","",code) or "unknown"
    if dimension=="employerMunicipality": return _pqavs_municipality(code) or "unknown"
    if dimension=="employerUf":
        uf_by_ibge={value:key for key,value in PREDEFINED_UF_CODES.items()}
        normalized=re.sub(r"\D","",code)
        return uf_by_ibge.get(normalized,code if code in PREDEFINED_UF_CODES else "unknown")
    if dimension in {"accidentType","accidentLocation","outcome","workLeave","regime","workAgent","conduct","cat"}:
        return code if re.fullmatch(r"[A-Z0-9]{1,8}",code) else "unknown"
    if dimension in {"diagnosis","accidentCause","injuryDiagnosis"}: return re.sub(r"[^A-Z0-9.]","",code) or "unknown"
    return code

def _sinan_workhealth_db(year: int, prefix: str) -> Path:
    folder=UPLOADS/".cache"/"sinan-workhealth"
    folder.mkdir(parents=True,exist_ok=True)
    return folder/f"{prefix.lower()}-{year}-v4.sqlite3"

def _sinan_workhealth_source(prefix: str, year: int, progress=None, include_combinations: bool=False) -> dict[str,Any]:
    """Stream a national SINAN DBC into local aggregates, optionally preserving cross-field combinations."""
    target=_sinan_workhealth_db(year,prefix)
    lock=target.with_suffix(".lock")
    def read_meta(db):
        try:
            row=db.execute("SELECT stage,fetched_at,available,updated_at,fields,records,invalid_dates FROM source_meta WHERE id=1").fetchone()
            if not row: return None
            return {"stage":row[0],"fetched_at":float(row[1]),"available":bool(row[2]),"updatedAt":row[3],"fields":json.loads(row[4]),"records":int(row[5]),"invalidDates":int(row[6])}
        except (sqlite3.Error,ValueError,TypeError): return None
    with interprocess_lock(lock):
        db=sqlite3.connect(str(target),timeout=90)
        try:
            db.execute("CREATE TABLE IF NOT EXISTS counts (municipality TEXT NOT NULL, month INTEGER NOT NULL, dimension TEXT NOT NULL, category TEXT NOT NULL, amount INTEGER NOT NULL, PRIMARY KEY(municipality,month,dimension,category))")
            db.execute("CREATE TABLE IF NOT EXISTS combinations (municipality TEXT NOT NULL, month INTEGER NOT NULL, categories TEXT NOT NULL, amount INTEGER NOT NULL, PRIMARY KEY(municipality,month,categories))")
            db.execute("CREATE INDEX IF NOT EXISTS idx_workhealth_combinations_month ON combinations(municipality,month)")
            db.execute("CREATE TABLE IF NOT EXISTS combination_meta (id INTEGER PRIMARY KEY CHECK(id=1), version INTEGER NOT NULL)")
            db.execute("CREATE TABLE IF NOT EXISTS source_meta (id INTEGER PRIMARY KEY CHECK(id=1), stage TEXT, fetched_at REAL NOT NULL, available INTEGER NOT NULL, updated_at TEXT, fields TEXT NOT NULL, records INTEGER NOT NULL, invalid_dates INTEGER NOT NULL)")
            db.execute("CREATE INDEX IF NOT EXISTS idx_workhealth_month ON counts(municipality,month,dimension)")
            meta=read_meta(db)
            combo_meta=db.execute("SELECT version FROM combination_meta WHERE id=1").fetchone()
            combinations_ready=bool(combo_meta and int(combo_meta[0])==1)
            if meta:
                freshness=86400 if not meta["available"] else 60*86400 if meta["stage"]=="FINAIS" else 7*86400
                if time.time()-meta["fetched_at"]<freshness and (not include_combinations or not meta["available"] or combinations_ready):
                    meta["path"]=target
                    return meta
            dbc=None; dbf=None
            try:
                dbc,stage=_sinan_dbc_download(prefix,year,progress)
                if dbc is None:
                    fetched=time.time()
                    db.execute("BEGIN IMMEDIATE")
                    db.execute("DELETE FROM counts")
                    db.execute("DELETE FROM combinations")
                    db.execute("INSERT OR REPLACE INTO combination_meta VALUES (1,?)",(1 if include_combinations else 0,))
                    db.execute("INSERT OR REPLACE INTO source_meta VALUES (1,NULL,?,0,?,?,0,0)",(fetched,date.today().isoformat(),json.dumps([],separators=(",",":"))))
                    db.commit()
                    return {"stage":None,"fetched_at":fetched,"available":False,"updatedAt":date.today().isoformat(),"fields":[],"records":0,"invalidDates":0,"path":target}
                if progress: progress(23,f"Descompactando {_national_dbc_name(prefix,year)}.dbc")
                dbf=Path(decompress(dbc))
                _,_,_,layout=dbf_layout(dbf)
                required=["DT_NOTIFIC","ID_MUNICIP"]+( ["DOENCA_TRA"] if prefix=="IEXO" else [] )
                missing=[field for field in required if field not in layout]
                if missing: raise ValueError(f"A base SINAN {_national_dbc_name(prefix,year)} não contém os campos essenciais: {', '.join(missing)}.")
                available_dimensions=[]; field_for_dimension={}
                for key,label,candidates in _sinan_workhealth_dimensions(prefix):
                    if key in {"workExperience","riskExposureTime","leaveDuration"}:
                        field=tuple(candidates) if all(candidate in layout for candidate in candidates) else None
                    else:
                        field=next((candidate for candidate in candidates if candidate in layout),None)
                    if field:
                        available_dimensions.append(key); field_for_dimension[key]=field
                dimension_fields=(candidate for field in field_for_dimension.values() for candidate in (field if isinstance(field,tuple) else (field,)))
                fields=["DT_NOTIFIC","ID_MUNICIP"]+( ["DOENCA_TRA"] if prefix=="IEXO" else [] )+list(dict.fromkeys(dimension_fields))
                processed=[0]; accepted=0; invalid_dates=0
                pending=defaultdict(int); pending_combinations=defaultdict(int)
                def flush():
                    if pending:
                        db.executemany("INSERT INTO counts(municipality,month,dimension,category,amount) VALUES(?,?,?,?,?) ON CONFLICT(municipality,month,dimension,category) DO UPDATE SET amount=amount+excluded.amount",((municipality,month,dimension,category,amount) for (municipality,month,dimension,category),amount in pending.items()))
                        pending.clear()
                    if pending_combinations:
                        db.executemany("INSERT INTO combinations(municipality,month,categories,amount) VALUES(?,?,?,?) ON CONFLICT(municipality,month,categories) DO UPDATE SET amount=amount+excluded.amount",((municipality,month,categories,amount) for (municipality,month,categories),amount in pending_combinations.items()))
                        pending_combinations.clear()
                def scan(done,total):
                    if progress: progress(min(88,25+int(63*done/max(1,total))),f"Agrupando {_national_dbc_name(prefix,year)} · {done:,} de {total:,} notificações".replace(",","."))
                db.execute("BEGIN IMMEDIATE")
                db.execute("DELETE FROM counts")
                db.execute("DELETE FROM combinations")
                db.execute("INSERT OR REPLACE INTO combination_meta VALUES (1,?)",(0,))
                for values in iter_dbf_fields(dbf,fields,processed_counter=processed,scan_callback=scan if progress else None):
                    row=dict(zip(fields,values))
                    # SINAN IEXO contains all exposure settings. This report is
                    # explicitly occupational, so include only the official
                    # work/occupation flag marked Sim (1); 2 and 9 are excluded.
                    if prefix=="IEXO" and _sinan_code(row.get("DOENCA_TRA")).strip()!="1":
                        continue
                    notified=_pqavs_date(row.get("DT_NOTIFIC"))
                    municipality=_pqavs_municipality(row.get("ID_MUNICIP"))
                    if notified is None or notified.year!=year or not municipality:
                        invalid_dates+=1
                        continue
                    month=notified.month; accepted+=1
                    pending[(municipality,month,"__total__","all")]+=1
                    category_values={}
                    for dimension,field in field_for_dimension.items():
                        raw=tuple(row.get(candidate) for candidate in field) if isinstance(field,tuple) else row.get(field)
                        category=_sinan_workhealth_category(dimension,raw)
                        pending[(municipality,month,dimension,category)]+=1
                        category_values[dimension]=category
                    if include_combinations:
                        categories=json.dumps(category_values,ensure_ascii=True,separators=(",",":"),sort_keys=True)
                        pending_combinations[(municipality,month,categories)]+=1
                    if len(pending)+len(pending_combinations)>=50000: flush()
                flush()
                fetched=time.time(); updated=date.today().isoformat()
                db.execute("INSERT OR REPLACE INTO combination_meta VALUES (1,?)",(1 if include_combinations else 0,))
                db.execute("INSERT OR REPLACE INTO source_meta VALUES (1,?,?,?,?,?,?,?)",(stage,fetched,1,updated,json.dumps(available_dimensions,separators=(",",":")),accepted,invalid_dates))
                db.commit()
                return {"stage":stage,"fetched_at":fetched,"available":True,"updatedAt":updated,"fields":available_dimensions,"records":accepted,"invalidDates":invalid_dates,"path":target}
            except Exception:
                db.rollback()
                cached=read_meta(db)
                if cached and (combinations_ready or not include_combinations):
                    cached["stale"]=True; cached["path"]=target
                    return cached
                if cached and not combinations_ready:
                    raise RuntimeError("Não foi possível reconstruir a tabela cruzada desta base. Tente novamente quando a fonte do SINAN estiver disponível.")
                raise
            finally:
                if dbc is not None: dbc.unlink(missing_ok=True)
                if dbf is not None: dbf.unlink(missing_ok=True)
        finally: db.close()

def _sinan_workhealth_value_label(prefix: str, dimension: str, category: str, municipalities: dict[str,str]) -> str:
    if category=="unknown": return "Ignorado / não informado"
    if dimension=="sex": return {"1":"Masculino","2":"Feminino"}.get(category,f"Código {category}")
    if dimension=="age": return {"under1":"Menos de 1 ano","1-17":"1 a 17 anos","18-29":"18 a 29 anos","30-39":"30 a 39 anos","40-49":"40 a 49 anos","50-59":"50 a 59 anos","60plus":"60 anos ou mais"}.get(category,category)
    if dimension=="race": return {"1":"Branca","2":"Preta","3":"Amarela","4":"Parda","5":"Indígena"}.get(category,f"Código {category}")
    if dimension=="residence": return f"{municipalities.get(category,'Município não identificado')} · {category}"
    if dimension=="employerMunicipality": return f"{municipalities.get(category,'Município não identificado')} · {category}"
    if dimension=="employerUf": return f"{PREDEFINED_UF_NAMES.get(category,category)} · {category}"
    if dimension in {"workExperience","riskExposureTime","leaveDuration"}: return category
    if dimension=="occupation": return f"CBO {category}"
    if dimension=="economicActivity": return f"CNAE {category}"
    if dimension=="accidentType": return {"1":"Típico","2":"Trajeto","9":"Ignorado / não informado"}.get(category,f"Código {category}")
    if dimension=="accidentLocation": return {"1":"Instalações do contratante","2":"Via pública","3":"Instalações de terceiros","4":"Domicílio próprio","9":"Ignorado / não informado"}.get(category,f"Código {category}")
    if dimension=="employment": return {"01":"Empregado com carteira assinada","02":"Empregado sem carteira assinada","03":"Autônomo / conta própria","04":"Servidor público estatutário","05":"Servidor público celetista","06":"Aposentado","07":"Desempregado","08":"Trabalho temporário","09":"Cooperativado","10":"Trabalhador avulso","11":"Empregador","12":"Outros","99":"Ignorado / não informado"}.get(category,f"Código {category}")
    if dimension=="outcome" and prefix=="LERD": return {"1":"Cura","2":"Cura não confirmada","3":"Incapacidade temporária","4":"Incapacidade permanente parcial","5":"Incapacidade permanente total","6":"Óbito por doença relacionada ao trabalho","7":"Óbito por outra causa","8":"Outro","9":"Ignorado / não informado"}.get(category,f"Código {category}")
    if dimension=="outcome" and prefix=="ACGR": return {"1":"Cura","2":"Incapacidade temporária","3":"Incapacidade parcial permanente","4":"Incapacidade total permanente","5":"Óbito por acidente de trabalho grave","6":"Óbito por outra causa","7":"Outro","9":"Ignorado / não informado"}.get(category,f"Código {category}")
    if dimension=="outcome" and prefix=="ACBI": return {"1":"Alta com conversão sorológica","2":"Alta sem conversão sorológica","3":"Alta com paciente-fonte negativo","4":"Abandono","5":"Óbito pelo acidente","6":"Óbito por outra causa","9":"Ignorado / não informado"}.get(category,f"Código {category}")
    if dimension=="regime": return {"1":"Hospitalar","2":"Ambulatorial","3":"Hospitalar e ambulatorial","9":"Ignorado / não informado"}.get(category,f"Código {category}")
    if dimension=="leaveOutcome" and prefix=="LERD": return {"1":"Melhora","2":"Piora","9":"Ignorado / não informado"}.get(category,f"Código {category}")
    if dimension=="cat": return {"1":"Sim","2":"Não","3":"Não se aplica","9":"Ignorado / não informado"}.get(category,f"Código {category}")
    if dimension=="workAgent" and prefix=="ACBI": return {"1":"Agulha com lúmen","2":"Agulha sem lúmen","3":"Intracath","4":"Vidro","5":"Lâmina / lanceta","6":"Outros","9":"Ignorado / não informado"}.get(category,f"Código {category}")
    if dimension in {"diagnosis","confirmedDiagnosis","accidentCause","injuryDiagnosis"}: return f"CID-10 {category}"
    if dimension.startswith("workerTest"): return {"1":"Positivo","2":"Negativo","3":"Inconclusivo","4":"Não realizado","9":"Ignorado / não informado"}.get(category,f"Código {category}")
    if dimension.startswith("sourceTest"): return {"1":"Positivo","2":"Negativo","3":"Inconclusivo","4":"Em andamento","5":"Não realizado","9":"Ignorado / não informado"}.get(category,f"Código {category}")
    sinan_yes_no_dimensions={
        "LERD":{"symptomSensitivity","movementLimitation","muscleAlteration","movementReduction","inflammatorySigns","pain","otherSymptoms","taskLimitation","repetitiveWork","workBreaks","longWorkday","stressfulEnvironment","productionIncentive","associatedTuberculosis","associatedDiabetes","associatedAsthma","associatedLeprosy","associatedMentalHealth","associatedHypertension","otherWorkersAffected","workLeave","riskRemoval","personalProtection","workOrganizationChange","collectiveProtection","workplaceRemoval","otherConduct"},
        "IEXO":{"hospitalization"},
    }
    if dimension in sinan_yes_no_dimensions.get(prefix,set()):
        return {"1":"Sim","2":"Não","9":"Ignorado / não informado"}.get(category,f"Código {category}")
    if prefix=="IEXO":
        iexo_labels={
            "workExposureLocation":{"1":"Residência","2":"Ambiente de trabalho","3":"Trajeto do trabalho","4":"Serviço de saúde","5":"Escola / creche","6":"Ambiente externo","7":"Outro","9":"Ignorado / não informado"},
            "toxicAgent":{"01":"Medicamento","02":"Agrotóxico · uso agrícola","03":"Agrotóxico · uso doméstico","04":"Agrotóxico · saúde pública","05":"Raticida","06":"Produto veterinário","07":"Produto de uso domiciliar","08":"Cosmético / higiene pessoal","09":"Produto químico industrial","10":"Metal","11":"Droga de abuso","12":"Planta tóxica","13":"Alimento / bebida","14":"Outro","99":"Ignorado / não informado"},
            "productUse":{"1":"Inseticida","2":"Herbicida","3":"Carrapaticida","4":"Raticida","5":"Fungicida","6":"Preservante para madeira","7":"Outro","8":"Não se aplica","9":"Ignorado / não informado"},
            "workActivity":{"01":"Diluição","02":"Pulverização","03":"Tratamento de sementes","04":"Armazenagem","05":"Colheita","06":"Transporte","07":"Desinsetização","08":"Produção / formulação","09":"Outro","10":"Não se aplica","99":"Ignorado / não informado"},
            "exposureRoute":{"1":"Digestiva","2":"Cutânea","3":"Respiratória","4":"Ocular","5":"Parenteral","6":"Vaginal","7":"Transplacentária","8":"Outra","9":"Ignorado / não informado"},
            "exposureCircumstance":{"01":"Uso habitual","02":"Acidental","03":"Ambiental","04":"Uso terapêutico","05":"Prescrição inadequada","06":"Erro de administração","07":"Automedicação","08":"Abuso","09":"Ingestão de alimento / bebida","10":"Tentativa de suicídio","11":"Tentativa de aborto","12":"Violência / homicídio","13":"Outra","99":"Ignorado / não informado"},
            "exposureType":{"1":"Aguda · única","2":"Aguda · repetida","3":"Crônica","4":"Aguda sobre crônica","9":"Ignorado / não informado"},
            "caseClassification":{"1":"Intoxicação confirmada","2":"Só exposição","3":"Reação adversa","4":"Outro diagnóstico","5":"Síndrome de abstinência","9":"Ignorado / não informado"},
        }
        if dimension in iexo_labels: return iexo_labels[dimension].get(category,f"Código {category}")
    if dimension in {"exposurePercutaneous","exposureMucosa","exposureIntactSkin","exposureNonIntactSkin","exposureOther"} or dimension.startswith("epi") or dimension.startswith("conduct") or dimension in {"sourceKnown","vaccination"}:
        return {"1":"Sim","2":"Não","3":"Não se aplica","9":"Ignorado / não informado"}.get(category,f"Código {category}")
    if dimension in {"otherWorkers","medicalCare","outsourcedEmployer"}:
        return {"1":"Sim","2":"Não","3":"Não se aplica","9":"Ignorado / não informado"}.get(category,f"Código {category}")
    if dimension.startswith("affectedBodyPart"):
        return {"01":"Olho","02":"Cabeça","03":"Pescoço","04":"Tórax","05":"Abdome","06":"Mão","07":"Membro superior","08":"Membro inferior","09":"Pé","10":"Todo o corpo","11":"Outro","99":"Ignorado / não informado"}.get(category,f"Código {category}")
    if dimension=="organicMaterial": return {"1":"Sangue","2":"Líquor","3":"Líquido pleural","4":"Líquido ascítico","5":"Líquido amniótico","6":"Fluido com sangue","7":"Soro / plasma","8":"Outros","9":"Ignorado / não informado"}.get(category,f"Código {category}")
    if dimension=="circumstance": return {"01":"Medicação endovenosa","02":"Medicação intramuscular","03":"Medicação subcutânea","04":"Medicação intradérmica","05":"Punção para coleta de sangue","06":"Punção não especificada","07":"Descarte em saco de lixo","08":"Descarte em bancada, cama ou chão","09":"Lavanderia","10":"Lavagem de material","11":"Caixa de perfurocortantes","12":"Procedimento cirúrgico","13":"Procedimento odontológico","14":"Procedimento laboratorial","15":"Dextro","16":"Reencape","98":"Outros","99":"Ignorado / não informado"}.get(category,f"Código {category}")
    return f"Código {category}"

def predefined_sinan_workhealth(payload: dict[str,Any], progress=None):
    if progress is None: return _predefined_sinan_workhealth_impl(payload,None)
    stop=threading.Event(); progress_lock=threading.Lock(); latest={"percent":4,"stage":"Preparando as bases de saúde do trabalhador do SINAN"}
    def publish(percent,stage):
        with progress_lock: latest["percent"]=percent; latest["stage"]=stage
        progress(percent,stage)
    def heartbeat():
        while not stop.wait(4):
            try:
                with progress_lock: progress(latest["percent"],latest["stage"])
            except Exception: pass
    thread=threading.Thread(target=heartbeat,name="sinan-workhealth-progress",daemon=True); thread.start()
    try: return _predefined_sinan_workhealth_impl(payload,publish)
    finally: stop.set(); thread.join(timeout=1)

def _predefined_sinan_workhealth_impl(payload: dict[str,Any], progress=None):
    report_id=payload.get("predefinedReport")
    year=payload.get("year"); month=payload.get("month")
    uf=str(payload.get("uf") or "").upper(); municipality=str(payload.get("municipalityCode") or "")
    municipality_name=_report_label(payload.get("municipalityName") or "")[:100]
    view=str(payload.get("view") or "summary")
    if report_id!=SINAN_WORKHEALTH_REPORT_ID or view not in {"summary","detail","full"}: raise ValueError("Selecione uma visão válida para a análise de saúde do trabalhador.")
    if type(year) is not int or not 2007<=year<=date.today().year: raise ValueError("Selecione um ano entre 2007 e o ano atual.")
    if type(month) is not int or not 1<=month<=12: raise ValueError("Selecione um mês válido.")
    if uf not in PREDEFINED_UF_CODES or not re.fullmatch(r"\d{6}",municipality) or municipality[:2]!=PREDEFINED_UF_CODES[uf]: raise ValueError("Selecione um município notificante válido.")
    detail_code=str(payload.get("agravoCode") or "").upper()
    if view=="detail" and detail_code not in SINAN_WORKHEALTH_AGRAVOS: raise ValueError("Selecione um agravo relacionado ao trabalho para detalhar.")
    prefixes=[detail_code] if view=="detail" else list(SINAN_WORKHEALTH_AGRAVOS)
    loaded={}; source_errors=[]; failed_prefixes=[]
    for index,prefix in enumerate(prefixes,1):
        try:
            if progress:
                progress(5+int(72*(index-1)/max(1,len(prefixes))),f"Consultando {SINAN_WORKHEALTH_AGRAVOS[prefix]} · {index} de {len(prefixes)}")
            def source_progress(percent,stage):
                if progress:
                    source_fraction=max(0,min(1,(float(percent) if isinstance(percent,(int,float)) else 0)/100))
                    overall=5+int(72*((index-1+source_fraction)/max(1,len(prefixes))))
                    progress(overall,stage)
            loaded[prefix]=_sinan_workhealth_source(prefix,year,source_progress if progress else None,include_combinations=view=="detail")
        except Exception as exc:
            failed_prefixes.append(prefix)
            source_errors.append(f"{SINAN_WORKHEALTH_AGRAVOS[prefix]}: {str(exc)[:220]}")
    available={prefix:meta for prefix,meta in loaded.items() if meta.get("available")}
    municipalities={}
    try: municipalities=_sinan_ibge_municipalities()
    except Exception: pass
    rows=[]; published_prefixes=[]; missing_prefixes=[]; total_notifications=0
    if view=="detail":
        meta=available.get(detail_code)
        dimensions=[(dimension,label) for dimension,label,_ in _sinan_workhealth_dimensions(detail_code) if meta and dimension in set(meta.get("fields") or [])]
        if meta:
            with sqlite3.connect(str(meta["path"]),timeout=30) as db:
                total_row=db.execute("SELECT amount FROM counts WHERE municipality=? AND month=? AND dimension='__total__' AND category='all'",(municipality,month)).fetchone()
                total_notifications=int(total_row[0]) if total_row else 0
                combinations=db.execute("SELECT categories,amount FROM combinations WHERE municipality=? AND month=? ORDER BY amount DESC,categories",(municipality,month)).fetchall()
                combination_total=0
                for serialized,amount in combinations:
                    categories=json.loads(serialized)
                    notifications=int(amount); combination_total+=notifications
                    row={"notifications":notifications,"share":round(notifications*100/total_notifications,1) if total_notifications else 0}
                    for dimension,_label in dimensions:
                        code=str(categories.get(dimension,"unknown"))
                        row[dimension]=_sinan_workhealth_value_label(detail_code,dimension,code,municipalities)
                        row[f"{dimension}Code"]=code
                    rows.append(row)
                if combination_total!=total_notifications:
                    raise RuntimeError("A soma das combinações do detalhamento não corresponde ao total de notificações. Atualize a consulta para reconstruir os dados.")
        published_prefixes=[detail_code] if meta else []
        columns=[{"id":dimension,"label":label.upper(),"field":dimension,"type":"text","filterFields":[dimension,f"{dimension}Code"],"sortable":True,"filterable":True} for dimension,label in dimensions]
        columns.extend([
            {"id":"notifications","label":"NOTIFICAÇÕES","field":"notifications","type":"number","decimals":0,"sortField":"notifications"},
            {"id":"share","label":"% DO RECORTE","field":"share","type":"percent","decimals":1,"sortField":"share"},
        ])
        notes=[
            "Cada linha reúne valores que apareceram juntos nas mesmas notificações; a quantidade não representa pessoas únicas.",
            "A tabela mostra apenas campos presentes na ficha oficial do agravo selecionado.",
            "O percentual compara a linha com todas as notificações deste recorte. “Ignorado / não informado” quer dizer que o campo não foi preenchido; CBO, CNAE e CID-10 são códigos de ocupação, atividade econômica e diagnóstico.",
        ]
        unknown_by_dimension=[]
        for dimension,label in dimensions:
            unknown_total=sum(row["notifications"] for row in rows if row.get(f"{dimension}Code")=="unknown")
            if total_notifications and unknown_total:
                unknown_by_dimension.append((label,unknown_total,total_notifications))
        entirely_unknown=[name for name,unknown,total in unknown_by_dimension if unknown==total]
        if entirely_unknown:
            names=", ".join(entirely_unknown[:4])+(f" e mais {len(entirely_unknown)-4}" if len(entirely_unknown)>4 else "")
            reference=max((total for _,unknown,total in unknown_by_dimension if unknown==total),default=0)
            notes.append(f"Atenção: {names} estão sem preenchimento em todas as {reference} notificações deste recorte.")
        partial_unknown=[f"{name}: {unknown} de {total} notificações" for name,unknown,total in unknown_by_dimension if unknown<total]
        if partial_unknown:
            notes.append("Informação ausente: "+"; ".join(partial_unknown[:4])+(f"; e mais {len(partial_unknown)-4} campos" if len(partial_unknown)>4 else "."))
        if meta and meta.get("stale"): notes.append("A última leitura local foi mantida porque a fonte oficial não respondeu nesta tentativa.")
        if not meta: notes.append("A base desse agravo ainda não foi publicada para o ano selecionado.")
        kpis=[{"label":"NOTIFICAÇÕES DO AGRAVO","value":{"value":total_notifications} if meta else {"text":"—"}},{"label":"CAMPOS NA TABELA","value":{"value":len(dimensions)}}]
        establishment_name=SINAN_WORKHEALTH_AGRAVOS[detail_code]
        empty_state=(f"Não há notificações de {establishment_name.lower()} em {municipality_name or municipality} no mês selecionado." if meta and total_notifications==0 else "" if meta else "Não foi possível consultar a base desse agravo nesta tentativa." if detail_code in failed_prefixes else "A base desse agravo ainda não foi publicada para o ano selecionado.")
        records=total_notifications
    else:
        for prefix in SINAN_WORKHEALTH_AGRAVOS:
            meta=loaded.get(prefix)
            if not meta or not meta.get("available"):
                failed=prefix in failed_prefixes
                if not failed: missing_prefixes.append(prefix)
                rows.append({"code":prefix,"agravoCode":prefix,"agravoName":SINAN_WORKHEALTH_AGRAVOS[prefix],"notifications":None,"available":False,"sourceStatus":"Falha ao consultar" if failed else "Arquivo ainda não publicado","availableDimensions":"Consulte o status da base"})
                continue
            published_prefixes.append(prefix)
            with sqlite3.connect(str(meta["path"]),timeout=30) as db:
                found=db.execute("SELECT amount FROM counts WHERE municipality=? AND month=? AND dimension='__total__' AND category='all'",(municipality,month)).fetchone()
                amount=int(found[0]) if found else 0
                total_notifications+=amount
                fields=set(meta.get("fields") or [])
                available_dimensions=[label for key,label,_ in _sinan_workhealth_dimensions(prefix) if key in fields]
                dimensions=" · ".join(available_dimensions[:4])+(f" · +{len(available_dimensions)-4} campos" if len(available_dimensions)>4 else "") if available_dimensions else "Somente total de notificações"
                rows.append({"code":prefix,"agravoCode":prefix,"agravoName":SINAN_WORKHEALTH_AGRAVOS[prefix],"notifications":amount,"available":True,"sourceStatus":"Disponível · "+("base final" if meta.get("stage")=="FINAIS" else "base preliminar")+(" · leitura local" if meta.get("stale") else ""),"availableDimensions":dimensions,"sourceStage":meta.get("stage") or "","stale":bool(meta.get("stale"))})
        columns=[
            {"id":"agravo","label":"AGRAVO RELACIONADO AO TRABALHO","kind":"primary","primaryField":"agravoName","secondaryField":"agravoCode","filterFields":["agravoName","agravoCode"],"type":"text"},
            {"id":"notifications","label":"NOTIFICAÇÕES","metricId":"notifications","type":"number","decimals":0},
            {"id":"sourceStatus","label":"STATUS DA BASE","field":"sourceStatus","type":"text"},
            {"id":"availableDimensions","label":"DETALHAMENTO DISPONÍVEL","field":"availableDimensions","type":"text"},
            {"id":"detail","label":"DETALHAR","kind":"action","actionType":"sinan-workhealth-detail","actionLabel":"Abrir tabela →"},
        ]
        notes=[
            "O mês considera a data de notificação (DT_NOTIFIC), para comparar os nove agravos no mesmo critério. O total representa notificações registradas, não pessoas únicas.",
            "Na intoxicação exógena, entram somente notificações com DOENCA_TRA = 1 (exposição decorrente do trabalho/ocupação marcada como Sim); respostas Não e Ignorado não são somadas como casos ocupacionais.",
            "ACGR corresponde à ficha de acidente de trabalho grave; o recorte não representa a totalidade de acidentes leves.",
            "Cada agravo tem sua própria ficha; o detalhamento mostra somente os campos correspondentes que estão disponíveis na respectiva base.",
        ]
        final_sources=[]; preliminary_sources=[]; stale_sources=[]; invalid_total=0
        for prefix in published_prefixes:
            meta=loaded[prefix]
            (final_sources if meta.get("stage")=="FINAIS" else preliminary_sources).append(SINAN_WORKHEALTH_AGRAVOS[prefix])
            if meta.get("stale"): stale_sources.append(SINAN_WORKHEALTH_AGRAVOS[prefix])
            invalid_total+=int(meta.get("invalidDates") or 0)
        if final_sources: notes.append("Bases finais: "+", ".join(final_sources)+".")
        if preliminary_sources: notes.append("Bases preliminares: "+", ".join(preliminary_sources)+"; os registros podem ser revisados pela fonte oficial.")
        if stale_sources: notes.append("A última leitura local foi reaproveitada para: "+", ".join(stale_sources)+".")
        if invalid_total: notes.append(f"{invalid_total:,} registro(s) sem data de notificação ou município válido foram excluídos.".replace(",","."))
        if missing_prefixes: notes.append("Algumas bases de agravos não estão publicadas para o ano selecionado; elas não são apresentadas como zero. Os demais agravos disponíveis continuam na análise.")
        if source_errors: notes.append("Uma ou mais bases não puderam ser atualizadas nesta consulta; as demais fontes foram mantidas no resultado.")
        kpis=[{"label":"NOTIFICAÇÕES","value":{"value":total_notifications} if published_prefixes else {"text":"—"}},{"label":"AGRAVOS COM BASE PUBLICADA","value":{"value":len(published_prefixes)}}]
        establishment_name=None
        records=total_notifications
        empty_state=(f"Não há notificações dos agravos selecionados para {municipality_name or municipality} no mês escolhido." if published_prefixes and total_notifications==0 and not missing_prefixes and not source_errors else "" if published_prefixes else "Não foi possível consultar as bases do SINAN nesta tentativa." if source_errors else "Nenhum dos arquivos dos agravos selecionados está publicado para o ano escolhido.")
    return {
        "ok":True,"report":SINAN_WORKHEALTH_REPORT_ID,"view":view,"flatTable":True,"file":"SINAN · bases DBC oficiais",
        "year":year,"month":month,"uf":uf,"state":PREDEFINED_UF_NAMES[uf],"municipality":municipality_name or f"Município {municipality}","municipalityCode":municipality,
        "establishmentCode":detail_code if view=="detail" else None,"establishmentName":establishment_name,
        "columns":columns,"metrics":[{"id":"notifications","label":"Notificações","decimals":0}] if view!="detail" else [],"kpis":kpis,"rows":rows,"records":records,"emptyStateMessage":empty_state,
        "notes":notes,"filters":[{"label":"Município notificante","value":municipality_name or municipality}],"cachedAt":time.time(),
    }

def _pqavs_collect_arbo(prefix: str, file_year: int):
    valid_classes={"10","11","12","5"} if prefix=="DENG" else {"13","5"}
    fields=("SEM_NOT","NU_ANO","DT_NOTIFIC","ID_MUNICIP","ID_MN_RESI","CLASSI_FIN","EVOLUCAO","DT_ENCERRA","ID_UNIDADE")
    def collect(values):
        sem,nu_ano,raw_notification,notifying,resident,classification,evolution,raw_closing,unit=values
        if _sinan_code(evolution) not in {"2","3","4"}: return ()
        week=re.sub(r"\D","",str(sem or ""))
        reference_year=int(week[:4]) if len(week)>=6 else _pqavs_year(nu_ano)
        if reference_year!=file_year: return ()
        notification=_pqavs_date(raw_notification)
        if notification is None: return ()
        month=notification.month if notification.year==file_year else (1 if notification.year<file_year else 12)
        closing=_pqavs_date(raw_closing)
        on_time=bool(closing and _sinan_code(classification) in valid_classes and 0<=(closing-notification).days<=60)
        increments={"deaths":1,"onTime":int(on_time),"closed":int(closing is not None)}
        unit_code=re.sub(r"\D","",_sinan_code(unit))[:7]
        item={"disease":prefix,"notified":notification.isoformat(),"closed":closing.isoformat() if closing else "","classification":_sinan_code(classification),"evolution":_sinan_code(evolution),"unit":unit_code.zfill(7) if unit_code else "","resident":_pqavs_municipality(resident),"notifying":_pqavs_municipality(notifying)}
        output=[]
        for basis,raw in (("n",notifying),("r",resident)):
            municipality=_pqavs_municipality(raw)
            if municipality: output.append((municipality,f"{basis}|{month}",increments,None if closing else notification.isoformat(),item))
        return output
    return fields,collect

def _pqavs_collect_congenital(_file_year: int):
    fields=("NU_IDADE_N","DT_DIAG","DT_NOTIFIC","ID_MN_RESI","EVO_DIAG_N")
    def collect(values):
        raw_age,raw_diagnosis,raw_notification,resident,final=values
        # Same rule as the DATHI panel used by PQA-VS (checked against Belém
        # 2022: 372 recente + 19 aborto + 10 natimorto = 401): count diagnóstico
        # final 1 (recente), 3 (aborto) and 4 (natimorto); leave out 2 (tardia)
        # and 5 (descartado). TabNet labels code 4 differently; the panel prevails.
        final=_sinan_code(final)
        if final not in {"1","3","4"}: return ()
        reference=_pqavs_date(raw_diagnosis) or _pqavs_date(raw_notification)
        municipality=_pqavs_municipality(resident)
        if reference is None or not municipality: return ()
        return ((municipality,f"{reference.year}|{reference.month}",{"congenital":1},None),)
    return fields,collect

def _pqavs_collect_pregnant(_file_year: int):
    fields=("DT_DIAG","DT_NOTIFIC","ID_MN_RESI")
    def collect(values):
        raw_diagnosis,raw_notification,resident=values
        reference=_pqavs_date(raw_diagnosis) or _pqavs_date(raw_notification)
        municipality=_pqavs_municipality(resident)
        if reference is None or not municipality: return ()
        return ((municipality,f"{reference.year}|{reference.month}",{"pregnant":1},None),)
    return fields,collect

def _pqavs_collect_violence(file_year: int):
    fields=("NU_ANO","DT_NOTIFIC","ID_MUNICIP","CS_RACA")
    def collect(values):
        nu_ano,raw_notification,notifying,race=values
        if _pqavs_year(nu_ano)!=file_year: return ()
        notification=_pqavs_date(raw_notification)
        municipality=_pqavs_municipality(notifying)
        if notification is None or not municipality: return ()
        race=_sinan_code(race)
        month=notification.month if notification.year==file_year else (1 if notification.year<file_year else 12)
        return ((municipality,str(month),{"total":1,"valid":int(race in {"1","2","3","4","5"}),"ignored":int(race=="9"),"blank":int(race not in {"1","2","3","4","5","9"})},None),)
    return fields,collect

def _pqavs_collect_leprosy(_file_year: int):
    fields=("DT_DIAG","MODOENTR","TPALTA_N","CLASSATUAL","ESQ_ATU_N","MUNIRESAT","ID_MN_RESI","CONTREG","CONTEXAM","ID_UNIDADE","ID_UNID_AT")
    def collect(values):
        raw_diagnosis,entry,exit_type,current_class,current_scheme,current_residence,resident,registered,examined,unit,current_unit=values
        diagnosis=_pqavs_date(raw_diagnosis)
        municipality=_pqavs_municipality(current_residence) or _pqavs_municipality(resident)
        if diagnosis is None or not municipality: return ()
        output=[(municipality,f"{diagnosis.year}|{diagnosis.month}|all",{"notifications":1},None)]
        unit_code=re.sub(r"\D","",_sinan_code(unit))[:7]
        unit_code=unit_code.zfill(7) if unit_code else ""
        if unit_code:
            output.append((municipality,f"{diagnosis.year}|{diagnosis.month}|all|{unit_code}",{"notifications":1},None))
        if _sinan_code(entry)!="1" or _sinan_code(exit_type) in {"3","4","5","8","9"}: return tuple(output)
        current_class=_sinan_code(current_class); current_scheme=_sinan_code(current_scheme)
        group="pb" if current_class=="1" and current_scheme=="1" else "mb" if current_class=="2" and current_scheme=="2" else ""
        if group:
            registered=_pqavs_int(registered); examined=_pqavs_int(examined)
            def normalized_unit(value):
                code=re.sub(r"\D","",_sinan_code(value))[:7]
                return code.zfill(7) if code else ""
            item={"diagnosed":diagnosis.isoformat(),"group":group,"unit":unit_code,"currentUnit":normalized_unit(current_unit),"registered":registered,"examined":examined,"exit":_sinan_code(exit_type)}
            output.append((municipality,f"{diagnosis.year}|{diagnosis.month}|{group}",{"cases":1,"registered":registered,"examined":examined},None,item))
        return tuple(output)
    return fields,collect

def _pqavs_collect_tuberculosis(_file_year: int):
    fields=("DT_DIAG","TRATAMENTO","FORMA","SITUA_ENCE","BACILOSC_E","BACILOS_E2","CULTURA_ES","TEST_MOLEC","ID_MN_RESI","NU_CONTATO","NU_COMU_EX","ID_MUNICIP","ID_MUNIC_A")
    def collect(values):
        raw_diagnosis,entry,form,closing,smear,smear2,culture,molecular,resident,identified,examined,notifying,current_unit=values
        diagnosis=_pqavs_date(raw_diagnosis)
        if diagnosis is None: return ()
        notifying=_pqavs_municipality(notifying)
        bases=(("r",_pqavs_municipality(resident)),("u",_pqavs_municipality(current_unit) or notifying),("n",notifying))
        output=[(municipality,f"{basis}|{diagnosis.year}|{diagnosis.month}",{"notifications":1},None) for basis,municipality in bases if municipality]
        if _sinan_code(entry) not in {"1","4","6"} or _sinan_code(form) not in {"1","3"} or _sinan_code(closing)=="6": return tuple(output)
        confirmed=_sinan_code(smear)=="1" or _sinan_code(smear2)=="1" or _sinan_code(culture)=="1" or _sinan_code(molecular) in {"1","2"}
        increments={"pulmonaryCases":1,"cases":int(confirmed),"identified":_pqavs_int(identified) if confirmed else 0,"examined":_pqavs_int(examined) if confirmed else 0}
        lab=[label for flag,label in ((_sinan_code(smear)=="1" or _sinan_code(smear2)=="1","Baciloscopia"),(_sinan_code(culture)=="1","Cultura"),(_sinan_code(molecular) in {"1","2"},"Teste rápido molecular")) if flag]
        item={"diagnosed":diagnosis.isoformat(),"entry":_sinan_code(entry),"form":_sinan_code(form),"lab":lab,"identified":increments["identified"],"examined":increments["examined"],"closing":_sinan_code(closing)} if confirmed else None
        output.extend((municipality,f"{basis}|{diagnosis.year}|{diagnosis.month}",increments,None,item) for basis,municipality in bases if municipality)
        return tuple(output)
    return fields,collect

# ---------------------------------------------------------------------------
# Doença de Chagas: forma aguda (SINAN, CHAGBRaa.dbc) e crônica (e-SUS
# Notifica, DCCRBRaa.dbc, desde 2023). A base crônica já veio de duas formas:
# as primeiras exportações gravavam rótulos de texto sem acento, datas
# DD/MM/AAAA e um campo CNES (às vezes com um CNS de 15 dígitos, que nunca deve
# ser exibido); as atuais (2023 a 2025 republicadas) gravam códigos numéricos,
# datas AAAAMMDD e não trazem CNES. Os códigos seguem os .cnv do TabWin
# (ESUSNOTIFICA/AUXILIAR/TAB_ESUSNOTIFICA_DCCR.zip) e a Nota Informativa da
# base (ESUSNOTIFICA/DOCS/Nota_informativa_dcc_18_09_26.pdf); o leitor
# converte cada código para o rótulo de texto antigo, que é a chave usada no
# restante do relatório.
# ---------------------------------------------------------------------------
CHAGAS_REPORT_ID="chagas-aguda-cronica"
CHAGAS_FIRST_YEAR=2017
CHAGAS_CHRONIC_FIRST_YEAR=2023
CHAGAS_ACUTE_CLASSES={"1":"Confirmado","2":"Descartado","8":"Inconclusivo","":"Em investigação"}
CHAGAS_ACUTE_ROUTES={"1":"Transfusional","2":"Vetorial","3":"Vertical","4":"Acidental","5":"Oral","6":"Outra","9":"Ignorado","":"Não informado"}
CHAGAS_ACUTE_EVOLUTION={"1":"Vivo","2":"Óbito por doença de Chagas aguda","3":"Óbito por outras causas","9":"Ignorado","":"Não informado"}
CHAGAS_CHRONIC_FORMS={"indeterminada":"Indeterminada","cardiaca leve/moderada":"Cardíaca leve/moderada","cardiaca avancada":"Cardíaca avançada","digestiva":"Digestiva","cardiodigestiva":"Cardiodigestiva","em investigacao":"Em investigação","":"Não preenchida"}
CHAGAS_CHRONIC_SUSPICION={"triagem para doador de orgaos/tecidos":"Triagem para doador de órgãos/tecidos","receptor em transplante de orgaos/tecidos":"Receptor em transplante de órgãos/tecidos","banco de sangue":"Banco de sangue","pre-natal":"Pré-natal","rastreamento na aps":"Rastreamento na APS","rastreamento/busca ativa":"Rastreamento/busca ativa","busca ativa em registros (prontuarios, etc.)":"Busca ativa em registros (prontuários etc.)","busca ativa de familiares":"Busca ativa de familiares","busca ativa a partir do triatomineo na ud":"Busca ativa a partir do triatomíneo no domicílio","demanda espontanea - ubs":"Demanda espontânea · UBS","demanda espontanea: hospital ou servico especializado":"Demanda espontânea · hospital ou serviço especializado","servicos de assistencia em hiv/aids":"Serviço de assistência em HIV/aids","comite investigacao de obito":"Comitê de investigação de óbito","outros":"Outros","":"Não informado"}
CHAGAS_CHRONIC_CLOSING={"permanece em acompanhamento clinico":"Em acompanhamento clínico","obito por d. chagas":"Óbito por doença de Chagas","obito por outras causas":"Óbito por outras causas","abandono":"Abandono","cancelado/excluir":"Cancelado/excluído","em aberto":"Em aberto","":"Não preenchido"}
# Numeric codes of the current DCCR export -> the text keys above (forma.cnv, MO_SUSPEIT.cnv, st_encerra.cnv, sim_nao.cnv).
CHAGAS_CHRONIC_FORM_CODES={"1":"indeterminada","2":"cardiaca leve/moderada","3":"cardiaca avancada","4":"digestiva","5":"cardiodigestiva","6":"em investigacao"}
CHAGAS_CHRONIC_SUSPICION_CODES={"1":"triagem para doador de orgaos/tecidos","2":"receptor em transplante de orgaos/tecidos","3":"banco de sangue","4":"pre-natal","5":"rastreamento na aps","6":"rastreamento/busca ativa","7":"busca ativa em registros (prontuarios, etc.)","8":"busca ativa de familiares","9":"busca ativa a partir do triatomineo na ud","10":"demanda espontanea - ubs","11":"demanda espontanea: hospital ou servico especializado","12":"servicos de assistencia em hiv/aids","13":"comite investigacao de obito","14":"outros"}
CHAGAS_CHRONIC_CLOSING_CODES={"1":"permanece em acompanhamento clinico","2":"obito por d. chagas","3":"obito por outras causas","4":"abandono","5":"cancelado/excluir","9":"em aberto"}
CHAGAS_CHRONIC_YES_NO_CODES={"1":"sim","2":"nao"}

def _chagas_text(value: Any) -> str:
    raw=repair_mojibake_text(str(value or "")).strip()
    return "".join(char for char in unicodedata.normalize("NFKD",raw) if not unicodedata.combining(char)).casefold()

def _chagas_coded(value: Any, codes: dict[str,str]) -> str:
    """Text key of a DCCR category, whether the file stores the old text label or the current numeric code."""
    text=_chagas_text(value)
    if re.fullmatch(r"\d+",text):
        code=str(int(text))
        return codes.get(code,f"codigo {code}")
    return text

def _chagas_chronic_label(value: str, labels: dict[str,str]) -> str:
    if value in labels: return labels[value]
    match=re.fullmatch(r"codigo (\d+)",value)
    if match: return f"Código {match.group(1)}"
    return _report_label(value).capitalize()

def _chagas_br_date(value: Any):
    """DCCR dates: DD/MM/AAAA in the first exports, AAAAMMDD in the current ones."""
    raw=str(value or "").strip()
    match=re.fullmatch(r"(\d{2})/(\d{2})/(\d{4})",raw)
    if match:
        try: return date(int(match.group(3)),int(match.group(2)),int(match.group(1)))
        except ValueError: return None
    return _pqavs_date(raw) if re.fullmatch(r"\d{8}",raw) else None

def _chagas_cnes(value: Any) -> str:
    code=re.sub(r"\D","",str(value or ""))
    return code if len(code)==7 else ""

def _chagas_age(value: Any) -> str:
    raw=re.sub(r"\D","",str(value or ""))
    if len(raw)<2: return ""
    number=int(raw[1:]); unit=raw[0]
    if unit=="4": return f"{number} {'ano' if number==1 else 'anos'}"
    if unit=="3": return f"{number} {'mês' if number==1 else 'meses'}"
    if unit=="2": return f"{number} {'dia' if number==1 else 'dias'}"
    if unit=="1": return f"{number} h"
    return ""

def _chagas_collect_acute(file_year: int):
    fields=("DT_NOTIFIC","NU_ANO","ID_MUNICIP","ID_MN_RESI","ID_UNIDADE","CS_SEXO","NU_IDADE_N","CLASSI_FIN","EVOLUCAO","CON_PROVAV","COMUNINF","ESPECIFICO","TEMPO","DT_ENCERRA")
    def collect(values):
        raw_notification,nu_ano,notifying,resident,unit,sex,age,classification,evolution,route,infection,treated,days,raw_closing=values
        notification=_pqavs_date(raw_notification)
        if notification is None or (_pqavs_year(nu_ano) or notification.year)!=file_year: return ()
        month=notification.month if notification.year==file_year else (1 if notification.year<file_year else 12)
        classification=_sinan_code(classification); evolution=_sinan_code(evolution); route=_sinan_code(route)
        confirmed=classification=="1"
        increments={"acuteNotified":1,"acuteConfirmed":int(confirmed),"acuteOral":int(confirmed and route=="5"),"acuteOpen":int(classification==""),"acuteDeaths":int(confirmed and evolution=="2")}
        closing=_pqavs_date(raw_closing)
        item={"type":"A","notified":notification.isoformat(),"closed":closing.isoformat() if closing else "","unit":_chagas_cnes(unit),"sex":_sinan_code(sex).upper(),"age":_chagas_age(age),"resident":_pqavs_municipality(resident),"classification":classification,"evolution":evolution,"route":route,"infection":_pqavs_municipality(infection),"treated":_sinan_code(treated),"days":_pqavs_int(days)}
        output=[]
        for basis,raw in (("n",notifying),("r",resident)):
            municipality=_pqavs_municipality(raw)
            if municipality: output.append((municipality,f"{basis}|{month}",increments,None,item))
        return tuple(output)
    return fields,collect

def _chagas_collect_chronic(file_year: int):
    fields=("DT_NOTIFIC","CD_MUNICIP","CD_MN_RESI","CNES","CS_SEXO","NU_IDADE_N","ANO_DIAG","MO_SUSPEIT","FORMA","TRAT_BNZ","TRAT_NFX","BUSCAATIVA","ST_ENCERRA","DT_ENCERRA")
    def collect(values):
        raw_notification,notifying,resident,unit,sex,age,diagnosis_year,suspicion,form,bnz,nfx,active_search,closing,raw_closing=values
        notification=_chagas_br_date(raw_notification)
        if notification is None or notification.year!=file_year: return ()
        form=_chagas_coded(form,CHAGAS_CHRONIC_FORM_CODES); closing=_chagas_coded(closing,CHAGAS_CHRONIC_CLOSING_CODES)
        bnz=_chagas_coded(bnz,CHAGAS_CHRONIC_YES_NO_CODES)=="sim"; nfx=_chagas_coded(nfx,CHAGAS_CHRONIC_YES_NO_CODES)=="sim"
        increments={"chronicNotified":1,"chronicCardiac":int(form in {"cardiaca leve/moderada","cardiaca avancada"}),"chronicDigestive":int(form in {"digestiva","cardiodigestiva"}),"chronicBlank":int(form==""),"chronicTreated":int(bnz or nfx),"chronicDeaths":int(closing=="obito por d. chagas")}
        closed=_chagas_br_date(raw_closing)
        sex_text=_chagas_text(sex)
        item={"type":"C","notified":notification.isoformat(),"closed":closed.isoformat() if closed else "","unit":_chagas_cnes(unit),"sex":"F" if sex_text.startswith("f") else "M" if sex_text.startswith("m") else "","age":_chagas_age(age),"resident":_pqavs_municipality(resident),"form":form,"closing":closing,"suspicion":_chagas_coded(suspicion,CHAGAS_CHRONIC_SUSPICION_CODES)[:80],"treatment":" + ".join(name for flag,name in ((bnz,"Benznidazol"),(nfx,"Nifurtimox")) if flag),"activeSearch":_chagas_coded(active_search,CHAGAS_CHRONIC_YES_NO_CODES),"diagnosisYear":_pqavs_year(diagnosis_year)}
        output=[]
        for basis,raw in (("n",notifying),("r",resident)):
            municipality=_pqavs_municipality(raw)
            if municipality: output.append((municipality,f"{basis}|{notification.month}",increments,None,item))
        return tuple(output)
    return fields,collect

# ---------------------------------------------------------------------------
# Mortalidade materna e fetal (SIM, arquivos nacionais DOMAT/DOFET/DOINF por
# município de residência) com nascidos vivos do SINASC.
# DOMAT já traz só óbitos maternos (capítulo O, sem os tardios O96/O97).
# ---------------------------------------------------------------------------
MATERNAL_REPORT_ID="sim-mortalidade-materna-fetal"
MATERNAL_FIRST_YEAR=2010
SIM_MATERNAL_MOMENT={"1":"Na gravidez","2":"No parto","3":"No abortamento","4":"Até 42 dias após o parto","5":"De 43 dias a 1 ano após o parto","8":"Fora desses períodos","9":"Ignorado","":"Não informado"}
SIM_FETAL_MOMENT={"1":"Antes do parto","2":"Durante o parto","3":"Depois do parto","9":"Ignorado","":"Não informado"}
SIM_DEATH_PLACE={"1":"Hospital","2":"Outro estabelecimento de saúde","3":"Domicílio","4":"Via pública","5":"Outro local","6":"Aldeia indígena","9":"Ignorado","":"Não informado"}
SIM_GESTATION_BANDS={"1":"Menos de 22 semanas","2":"22 a 27 semanas","3":"28 a 31 semanas","4":"32 a 36 semanas","5":"37 a 41 semanas","6":"42 semanas ou mais","9":"Ignorada","":"Não informada"}

def _sim_number(value: Any, low: int, high: int):
    raw=str(value or "").strip()
    return int(raw) if raw.isdigit() and low<=int(raw)<=high else None

def _sim_code7(value: Any) -> str:
    code=re.sub(r"\D","",str(value or ""))
    return code[-7:] if len(code) in {7,8} and (len(code)==7 or code.startswith("0")) else ""

def _sim_years(value: Any):
    raw=re.sub(r"\D","",str(value or ""))
    return int(raw[1:]) if len(raw)==3 and raw[0]=="4" else 100+int(raw[1:]) if len(raw)==3 and raw[0]=="5" else None

def _sim_collect_maternal(file_year: int):
    fields=("DTOBITO","CODMUNRES","CODMUNOCOR","IDADE","CAUSABAS","TPMORTEOCO","LOCOCOR","CODESTAB","DTINVESTIG","DTCONINV")
    def collect(values):
        raw_death,resident,occurrence,age,cause,moment,place,establishment,investigated,concluded=values
        death=_public_health_date(raw_death); municipality=_pqavs_municipality(resident)
        if death is None or death.year!=file_year or not municipality: return ()
        was_investigated=bool(str(investigated).strip() or str(concluded).strip())
        item={"type":"M","cause":re.sub(r"[^A-Z0-9]","",str(cause).upper())[:4],"age":_sim_years(age),"moment":_sinan_code(moment),"place":_sinan_code(place),"unit":_sim_code7(establishment),"occurrence":_pqavs_municipality(occurrence),"investigated":was_investigated}
        return ((municipality,f"r|{death.month}",{"maternal":1,"maternalInvestigated":int(was_investigated)},None,item),)
    return fields,collect

def _sim_collect_fetal(file_year: int):
    fields=("DTOBITO","CODMUNRES","CODMUNOCOR","SEMAGESTAC","GESTACAO","PESO","OBITOPARTO","PARTO","IDADEMAE","CAUSABAS","LOCOCOR","CODESTAB","DTINVESTIG","DTCONINV","DTCONCASO")
    def collect(values):
        raw_death,resident,occurrence,weeks,gestation_band,weight,moment,delivery,mother_age,cause,place,establishment,investigated,concluded,case_concluded=values
        death=_public_health_date(raw_death); municipality=_pqavs_municipality(resident)
        if death is None or death.year!=file_year or not municipality: return ()
        weeks=_sim_number(weeks,10,45); weight=_sim_number(weight,100,7000); gestation_band=_sinan_code(gestation_band)
        # Perinatal period: 22 completed weeks or more; without weeks, 500 g or more; without both, the gestation band.
        perinatal=(weeks>=22) if weeks is not None else (weight>=500) if weight is not None else gestation_band in {"2","3","4","5","6"}
        moment=_sinan_code(moment)
        # Fetal and infant deaths are investigated in their own SIM module, which records DTCONCASO.
        was_investigated=bool(str(investigated).strip() or str(concluded).strip() or str(case_concluded).strip())
        item={"type":"F","cause":re.sub(r"[^A-Z0-9]","",str(cause).upper())[:4],"motherAge":_sim_number(mother_age,10,60),"weeks":weeks,"gestationBand":gestation_band,"weight":weight,"moment":moment,"delivery":_sinan_code(delivery),"place":_sinan_code(place),"unit":_sim_code7(establishment),"occurrence":_pqavs_municipality(occurrence),"perinatal":perinatal,"investigated":was_investigated}
        return ((municipality,f"r|{death.month}",{"fetal":1,"fetalPerinatal":int(perinatal),"fetalAntepartum":int(moment=="1"),"fetalInvestigated":int(was_investigated)},None,item),)
    return fields,collect

def _sim_collect_infant(file_year: int):
    fields=("DTOBITO","CODMUNRES","IDADE")
    def collect(values):
        raw_death,resident,age=values
        death=_public_health_date(raw_death); municipality=_pqavs_municipality(resident)
        age=re.sub(r"\D","",str(age or ""))
        if death is None or death.year!=file_year or not municipality or len(age)!=3: return ()
        # IDADE: 0xx minutes, 1xx hours, 2xx days. Early neonatal = 0 to 6 days.
        early=age[0] in {"0","1"} or (age[0]=="2" and int(age[1:])<=6)
        return ((municipality,f"r|{death.month}",{"infant":1,"earlyNeonatal":int(early)},None),)
    return fields,collect

PQAVS_SOURCES={
    "DENG":("csv",lambda year:_pqavs_collect_arbo("DENG",year)),
    "CHIK":("csv",lambda year:_pqavs_collect_arbo("CHIK",year)),
    "SIFC":("dbc",_pqavs_collect_congenital),
    "SIFG":("dbc",_pqavs_collect_pregnant),
    "VIOL":("dbc",_pqavs_collect_violence),
    "HANS":("dbc",_pqavs_collect_leprosy),
    "TUBE":("dbc",_pqavs_collect_tuberculosis),
    "CHAG":("dbc",_chagas_collect_acute),
    "DCCR":("dbc",_chagas_collect_chronic),
    "DOMAT":("dbc",_sim_collect_maternal),
    "DOFET":("dbc",_sim_collect_fetal),
    "DOINF":("dbc",_sim_collect_infant),
}

# Fields a collector reads when present and receives as "" when the file no longer has them.
PQAVS_OPTIONAL_FIELDS={"DCCR":{"CNES"}}

PQAVS_COLLECTOR_VERSIONS={"SIFC":3,"HANS":4,"TUBE":4,"DENG":2,"CHIK":2,"CHAG":1,"DCCR":2,"DOMAT":1,"DOFET":2,"DOINF":1}

def _pqavs_source_target(prefix: str, year: int, uf: str):
    identity={"version":2,"prefix":prefix,"year":year,"uf":uf}
    if prefix in PQAVS_COLLECTOR_VERSIONS: identity["collector"]=PQAVS_COLLECTOR_VERSIONS[prefix]
    return cache_target("pqavs_sinan",identity)

def _pqavs_source(prefix: str, year: int, uf: str, progress=None):
    """Per-UF aggregates of one national SINAN file. The national file is read once and every UF is cached."""
    if year>date.today().year: return {"missing":True,"future":True,"municipalities":{},"year":year,"prefix":prefix}
    target=_pqavs_source_target(prefix,year,uf)
    def fresh(item):
        if not isinstance(item,dict) or not isinstance(item.get("municipalities"),dict): return False
        lifetime=86400 if item.get("missing") else 7*86400 if item.get("stage")!="FINAIS" else 60*86400
        return time.time()-float(item.get("fetched_at",0))<lifetime
    cached=cache_read(target)
    if fresh(cached): return cached
    folder=UPLOADS/".cache"/"sinan-dbc"
    folder.mkdir(parents=True,exist_ok=True)
    with interprocess_lock(folder/f"{prefix}-{year}.lock"):
        cached=cache_read(target)
        if fresh(cached): return cached
        kind,factory=PQAVS_SOURCES[prefix]
        fields,collect=factory(year)
        by_uf: dict[str,dict[str,dict[str,dict[str,Any]]]]={}
        scanned=0
        def add(entries):
            for entry in entries:
                municipality,key,increments,open_date=entry[:4]
                state=next((code for code,prefix_code in PREDEFINED_UF_CODES.items() if prefix_code==municipality[:2]),None)
                if state is None: continue
                bucket=by_uf.setdefault(state,{}).setdefault(municipality,{}).setdefault(key,{})
                for name,value in increments.items(): bucket[name]=bucket.get(name,0)+value
                if open_date: bucket.setdefault("open",[]).append(open_date)
                if len(entry)>4 and entry[4]: bucket.setdefault("items",[]).append(entry[4])
        stage=None; updated_at=date.today().isoformat()
        try:
            if kind=="csv":
                report_id="sinan-dengue" if prefix=="DENG" else "sinan-chikungunya"
                try: archive,updated_at=_sinan_dengue_archive(year,report_id,progress)
                except ValueError as exc:
                    if "ainda não está disponível" not in str(exc): raise
                    archive=None
                if archive is None: missing=True
                else:
                    missing=False; stage="CSV"
                    try:
                        expected=f"{prefix}BR{year%100:02d}.csv"
                        with zipfile.ZipFile(archive) as bundle:
                            info=next(entry for entry in bundle.infolist() if entry.filename.replace("\\","/").rsplit("/",1)[-1].casefold()==expected.casefold())
                            with bundle.open(info) as binary, io.TextIOWrapper(binary,encoding="latin1",newline="") as stream:
                                reader=csv.reader(stream,delimiter=",")
                                headers={str(name or "").lstrip("\ufeff").strip().upper():index for index,name in enumerate(next(reader,[]))}
                                missing_fields=[name for name in fields if name not in headers]
                                if missing_fields: raise ValueError("O CSV oficial do SINAN não contém os campos: "+", ".join(missing_fields))
                                positions=[headers[name] for name in fields]; width=max(positions)+1
                                for row in reader:
                                    scanned+=1
                                    if progress and scanned%50000==0:
                                        done=min(info.file_size,binary.tell())
                                        progress(min(88,32+int(56*done/max(1,info.file_size))),f"Lendo {prefix} {year} · {scanned:,} registros".replace(",","."))
                                    if len(row)<width: continue
                                    add(collect(tuple(row[index] for index in positions)))
                    finally:
                        archive.unlink(missing_ok=True)
            else:
                dbc,stage=_sinan_dbc_download(prefix,year,progress)
                missing=dbc is None
                if dbc is not None:
                    dbf=None
                    try:
                        if progress: progress(30,f"Descompactando {_national_dbc_name(prefix,year)}.dbc")
                        dbf=Path(decompress(dbc))
                        if progress: progress(34,f"Lendo {_national_dbc_name(prefix,year)} e somando por município")
                        _,_,_,layout=dbf_layout(dbf)
                        optional=PQAVS_OPTIONAL_FIELDS.get(prefix,set())
                        absent=[name for name in fields if name not in layout and name not in optional]
                        if absent: raise ValueError(f"A base {prefix} {year} não contém os campos: "+", ".join(absent))
                        available=[name for name in fields if name in layout]
                        processed=[0]
                        def scan(done,total):
                            if progress: progress(min(88,35+int(53*done/max(1,total))),f"Lendo {prefix} {year} · {done:,} de {total:,} registros".replace(",","."))
                        for values in iter_dbf_fields(dbf,available,processed_counter=processed,scan_callback=scan):
                            if len(available)!=len(fields):
                                found=dict(zip(available,values))
                                values=tuple(found.get(name,"") for name in fields)
                            add(collect(values))
                        scanned=processed[0]
                    finally:
                        dbc.unlink(missing_ok=True)
                        if dbf is not None: dbf.unlink(missing_ok=True)
        except (OSError,ValueError,TimeoutError):
            if isinstance(cached,dict) and isinstance(cached.get("municipalities"),dict):
                cached["stale"]=True
                return cached
            raise
        fetched_at=time.time()
        for state in PREDEFINED_UF_CODES:
            cache_write(_pqavs_source_target(prefix,year,state),{"fetched_at":fetched_at,"prefix":prefix,"year":year,"uf":state,"stage":stage,"missing":missing,"updatedAt":updated_at,"scanned":scanned,"municipalities":by_uf.get(state,{})},max_bytes=40_000_000,keep=400)
        result=cache_read(target)
        if not isinstance(result,dict): raise ValueError("Não foi possível salvar os totais do SINAN neste computador.")
        return result

def _pqavs_bucket(source: dict[str,Any], municipality: str, key: str) -> dict[str,Any]:
    return ((source.get("municipalities") or {}).get(municipality) or {}).get(key) or {}

def _pqavs_source_label(sources: list[dict[str,Any]]) -> str:
    parts=[]
    for item in sources:
        name=_national_dbc_name(str(item.get('prefix')),int(item.get('year',0)))
        if item.get("future"): continue
        if item.get("missing"): parts.append(f"{name} (ainda não publicado)")
        else: parts.append(f"{name} · {'base final' if item.get('stage')=='FINAIS' else 'CSV do Portal de Dados Abertos' if item.get('stage')=='CSV' else 'base preliminar'}"+(" · última leitura salva" if item.get("stale") else ""))
    return "; ".join(parts)

PQAVS_DETAIL_REPORTS={"pqavs-obitos-arboviroses","pqavs-contatos-hanseniase","pqavs-contatos-tuberculose"}
PQAVS_ARBO_CLASSES={"10":"Dengue","11":"Dengue com sinais de alarme","12":"Dengue grave","13":"Chikungunya","5":"Descartado","8":"Inconclusivo","":"Sem classificação final"}
PQAVS_ARBO_EVOLUTION={"2":"Óbito pelo agravo","3":"Óbito por outras causas","4":"Óbito em investigação"}
PQAVS_LEPROSY_EXIT={"":"Em tratamento / não preenchido","1":"Cura","2":"Transferência no mesmo município","6":"Óbito","7":"Abandono"}
PQAVS_TB_CLOSING={"":"Em aberto","1":"Cura","2":"Abandono","3":"Óbito por TB","4":"Óbito por outras causas","5":"Transferência","7":"TB drogarresistente","8":"Mudança de esquema","9":"Falência","10":"Abandono primário"}
PQAVS_TB_ENTRY={"1":"Caso novo","4":"Não sabe","6":"Pós-óbito"}
PQAVS_TB_FORM={"1":"Pulmonar","3":"Pulmonar + extrapulmonar"}

def _pqavs_br_date(value) -> str:
    parsed=_pqavs_date(value)
    return parsed.strftime("%d/%m/%Y") if parsed else "—"

def _pqavs_unit_names(codes, year: int, month: int):
    codes=sorted({code for code in codes if re.fullmatch(r"\d{7}",code or "")})
    if not codes: return {}
    try:
        metadata,_,_=_sinan_cnes_unit_metadata(codes,year,month)
    except Exception:
        return {}
    return {code:_report_label((metadata.get(code) or {}).get("name") or "") for code in codes}

def _pqavs_detail(report_id: str, items, year: int, month: int, today_value: date):
    """Case list behind one month: no names or personal identifiers, only what the public base carries."""
    def metric(key,label): return {"id":key,"label":label,"metricId":key,"type":"number","decimals":0}
    def unit_label(names, code):
        return names.get(code) or (f"CNES {code}" if code else "Unidade não informada")
    if report_id=="pqavs-contatos-hanseniase":
        names=_pqavs_unit_names([item.get("unit") for item in items]+[item.get("currentUnit") for item in items],year,month)
        rows=[]
        for item in items:
            registered=int(item.get("registered") or 0); examined=int(item.get("examined") or 0); pending=max(0,registered-examined)
            unit=item.get("unit") or ""; current=item.get("currentUnit") or ""
            current_label="Não informada" if not current else "Mesma unidade" if current==unit else unit_label(names,current)
            status="Sem contatos registrados" if registered==0 else (f"Faltam {pending} contato(s)" if pending else "Todos examinados")
            exit_code=item.get("exit") or ""
            rows.append({"code":str(month),"unitName":unit_label(names,unit),"unitCode":f"CNES {unit}" if unit else "","diagnosed":_pqavs_br_date(item.get("diagnosed")),"diagnosedSort":item.get("diagnosed") or "","cohort":f"{'PB' if item.get('group')=='pb' else 'MB'} · diagnóstico {item.get('cohortYear')}","currentUnit":current_label,"exit":PQAVS_LEPROSY_EXIT.get(exit_code,f"Código {exit_code}"),"registered":registered,"examined":examined,"pending":pending,"status":status})
        rows.sort(key=lambda row:(-row["pending"],row["registered"]!=0,row["diagnosedSort"]))
        columns=[{"id":"unit","label":"UNIDADE NOTIFICADORA","kind":"primary","primaryField":"unitName","secondaryField":"unitCode","filterFields":["unitName","unitCode"],"sortField":"unitName","type":"text","sticky":True},{"id":"diagnosed","label":"DIAGNÓSTICO","field":"diagnosed","sortField":"diagnosedSort","type":"text"},{"id":"cohort","label":"COORTE","field":"cohort","type":"text"},{"id":"currentUnit","label":"UNIDADE ATUAL","field":"currentUnit","type":"text"},{"id":"exit","label":"TIPO DE SAÍDA","field":"exit","type":"text"},metric("registered","CONTATOS REGISTRADOS"),metric("examined","CONTATOS EXAMINADOS"),metric("pending","CONTATOS PENDENTES"),{"id":"status","label":"SITUAÇÃO","field":"status","type":"text"}]
        metrics=[{"id":"registered","label":"Contatos registrados","decimals":0},{"id":"examined","label":"Contatos examinados","decimals":0},{"id":"pending","label":"Contatos pendentes","decimals":0}]
        note="Cada linha é um caso novo das coortes. A base pública não traz nome nem CNS: localize a ficha pela unidade e pela data de diagnóstico no SINAN local. Casos com contatos pendentes aparecem primeiro."
        empty="Não há casos novos das coortes neste mês."
    elif report_id=="pqavs-contatos-tuberculose":
        rows=[]
        for item in items:
            identified=int(item.get("identified") or 0); examined=int(item.get("examined") or 0); pending=max(0,identified-examined)
            status="Sem contatos identificados" if identified==0 else (f"Faltam {pending} contato(s)" if pending else "Todos examinados")
            closing=item.get("closing") or ""
            rows.append({"code":str(month),"diagnosed":_pqavs_br_date(item.get("diagnosed")),"diagnosedSort":item.get("diagnosed") or "","entry":PQAVS_TB_ENTRY.get(item.get("entry") or "","—"),"form":PQAVS_TB_FORM.get(item.get("form") or "","—"),"lab":", ".join(item.get("lab") or []) or "—","closing":PQAVS_TB_CLOSING.get(closing,f"Código {closing}"),"identified":identified,"examined":examined,"pending":pending,"status":status})
        rows.sort(key=lambda row:(-row["pending"],row["identified"]!=0,row["diagnosedSort"]))
        columns=[{"id":"diagnosed","label":"DIAGNÓSTICO","kind":"primary","primaryField":"diagnosed","secondaryField":"entry","filterFields":["diagnosed","entry"],"sortField":"diagnosedSort","type":"text","sticky":True},{"id":"form","label":"FORMA","field":"form","type":"text"},{"id":"lab","label":"CONFIRMAÇÃO LABORATORIAL","field":"lab","type":"text"},{"id":"closing","label":"SITUAÇÃO DE ENCERRAMENTO","field":"closing","type":"text"},metric("identified","CONTATOS IDENTIFICADOS"),metric("examined","CONTATOS EXAMINADOS"),metric("pending","CONTATOS PENDENTES"),{"id":"status","label":"SITUAÇÃO DOS CONTATOS","field":"status","type":"text"}]
        metrics=[{"id":"identified","label":"Contatos identificados","decimals":0},{"id":"examined","label":"Contatos examinados","decimals":0},{"id":"pending","label":"Contatos pendentes","decimals":0}]
        note="Cada linha é um caso novo de TB pulmonar com confirmação laboratorial. A base pública de tuberculose não traz a unidade de saúde nem identificação do paciente; use a data de diagnóstico para localizar a ficha no SINAN local."
        empty="Não há casos novos de TB pulmonar confirmada neste mês."
    else:
        names=_pqavs_unit_names([item.get("unit") for item in items],year,month)
        rows=[]
        for item in items:
            notified=_pqavs_date(item.get("notified")); closed=_pqavs_date(item.get("closed"))
            is_dengue=item.get("disease")=="DENG"
            valid={"10","11","12","5"} if is_dengue else {"13","5"}
            days=(closed-notified).days if closed and notified else None
            classification=item.get("classification") or ""
            if closed:
                on_time=days is not None and 0<=days<=60 and classification in valid
                if on_time: status="Encerrado no prazo"
                elif days is not None and days>60: status="Encerrado após 60 dias"
                else: status="Classificação fora da regra do numerador"
                in_denominator=True
            else:
                open_days=(today_value-notified).days if notified else 0
                on_time=False; in_denominator=open_days>60
                status=f"Em aberto há {open_days} dias · " + ("conta contra o indicador" if in_denominator else "ainda no prazo, fora do denominador")
            unit=item.get("unit") or ""
            rows.append({"code":str(month),"unitName":unit_label(names,unit),"unitCode":f"CNES {unit}" if unit else "","disease":"Dengue" if is_dengue else "Chikungunya","notified":_pqavs_br_date(item.get("notified")),"notifiedSort":item.get("notified") or "","closed":_pqavs_br_date(item.get("closed")) if closed else "Em aberto","days":days if days is not None else "","classification":PQAVS_ARBO_CLASSES.get(classification,f"Código {classification}"),"evolution":PQAVS_ARBO_EVOLUTION.get(item.get("evolution") or "","—"),"numerator":"Sim" if on_time else "Não","denominator":"Sim" if in_denominator else "Não","status":status})
        rows.sort(key=lambda row:(row["numerator"]=="Sim",row["notifiedSort"]))
        columns=[{"id":"unit","label":"UNIDADE NOTIFICADORA","kind":"primary","primaryField":"unitName","secondaryField":"unitCode","filterFields":["unitName","unitCode"],"sortField":"unitName","type":"text","sticky":True},{"id":"disease","label":"AGRAVO","field":"disease","type":"text"},{"id":"notified","label":"NOTIFICAÇÃO","field":"notified","sortField":"notifiedSort","type":"text"},{"id":"closed","label":"ENCERRAMENTO","field":"closed","type":"text"},{"id":"days","label":"DIAS ATÉ ENCERRAR","field":"days","type":"number","decimals":0},{"id":"classification","label":"CLASSIFICAÇÃO FINAL","field":"classification","type":"text"},{"id":"evolution","label":"EVOLUÇÃO","field":"evolution","type":"text"},{"id":"numerator","label":"NO NUMERADOR","field":"numerator","type":"text"},{"id":"denominator","label":"NO DENOMINADOR","field":"denominator","type":"text"},{"id":"status","label":"SITUAÇÃO","field":"status","type":"text"}]
        metrics=[]
        note="Cada linha é um óbito suspeito notificado no mês. Os que não entram no numerador aparecem primeiro. A base pública não traz nome nem CNS do paciente."
        empty="Não há óbitos suspeitos de dengue ou chikungunya neste mês."
    return {"rows":rows,"records":len(rows),"columns":columns,"metrics":metrics,"detailNote":note,"emptyStateMessage":empty}

def _chagas_detail(items, year: int, month: int):
    """Case list behind one month for both forms; the public bases carry no name or CNS, and CNS-looking values are dropped."""
    names=_pqavs_unit_names([item.get("unit") for item in items],year,month)
    try: municipalities=_sinan_ibge_municipalities()
    except Exception: municipalities={}
    def place(code): return municipalities.get(code) or (f"Município {code}" if code else "Não informado")
    sexes={"M":"Masculino","F":"Feminino","I":"Ignorado"}
    rows=[]
    for item in items:
        acute=item.get("type")=="A"
        unit=item.get("unit") or ""
        base={"code":str(month),"unitName":names.get(unit) or (f"CNES {unit}" if unit else "Unidade não informada" if acute else "Unidade não divulgada na base pública"),"unitCode":f"CNES {unit}" if unit else "","notified":_pqavs_br_date(item.get("notified")),"notifiedSort":item.get("notified") or "","person":" · ".join(part for part in (sexes.get(item.get("sex") or "",""),item.get("age") or "") if part) or "—","resident":place(item.get("resident") or "")}
        if acute:
            classification=item.get("classification") or ""
            treated=item.get("treated")
            treatment="Específico" + (f" · {item['days']} dias" if item.get("days") else "") if treated=="1" else "Sem tratamento específico" if treated=="2" else "Não informado"
            infection=item.get("infection") or ""
            base.update({"form":"Aguda · SINAN","status":CHAGAS_ACUTE_CLASSES.get(classification,f"Código {classification}"),"route":CHAGAS_ACUTE_ROUTES.get(item.get("route") or "",f"Código {item.get('route')}")+(f" · infecção em {place(infection)}" if infection else ""),"treatment":treatment,"outcome":CHAGAS_ACUTE_EVOLUTION.get(item.get("evolution") or "",f"Código {item.get('evolution')}"),"order":0 if classification=="1" else 1 if classification=="" else 2})
        else:
            form=item.get("form") or ""
            diagnosis=item.get("diagnosisYear")
            base.update({"form":"Crônica · e-SUS Notifica","status":_chagas_chronic_label(form,CHAGAS_CHRONIC_FORMS)+(f" · diagnóstico {diagnosis}" if diagnosis else ""),"route":_chagas_chronic_label(item.get("suspicion") or "",CHAGAS_CHRONIC_SUSPICION),"treatment":item.get("treatment") or "Sem prescrição informada","outcome":_chagas_chronic_label(item.get("closing") or "",CHAGAS_CHRONIC_CLOSING),"order":0})
        rows.append(base)
    rows.sort(key=lambda row:(row["form"],row.pop("order"),row["notifiedSort"]))
    columns=[
        {"id":"unit","label":"UNIDADE NOTIFICADORA","kind":"primary","primaryField":"unitName","secondaryField":"unitCode","filterFields":["unitName","unitCode"],"sortField":"unitName","type":"text","sticky":True},
        {"id":"form","label":"FICHA","field":"form","type":"text"},
        {"id":"notified","label":"NOTIFICAÇÃO","field":"notified","sortField":"notifiedSort","type":"text"},
        {"id":"person","label":"SEXO · IDADE","field":"person","type":"text"},
        {"id":"resident","label":"RESIDÊNCIA","field":"resident","type":"text"},
        {"id":"status","label":"CLASSIFICAÇÃO / FORMA CLÍNICA","field":"status","type":"text"},
        {"id":"route","label":"MODO DE INFECÇÃO / SUSPEIÇÃO","field":"route","type":"text"},
        {"id":"treatment","label":"TRATAMENTO","field":"treatment","type":"text"},
        {"id":"outcome","label":"EVOLUÇÃO / ENCERRAMENTO","field":"outcome","type":"text"},
    ]
    note="Cada linha é uma notificação do mês. Na forma aguda aparecem primeiro os confirmados, depois os em investigação e por fim os descartados ou inconclusivos. As bases públicas não trazem nome nem CNS do paciente."
    return {"rows":rows,"records":len(rows),"columns":columns,"metrics":[],"detailNote":note,"emptyStateMessage":"Não há notificações de doença de Chagas neste mês."}

def _predefined_chagas_impl(payload: dict[str,Any], progress=None):
    year=payload.get("year"); month=payload.get("month"); municipality=str(payload.get("municipalityCode") or "")
    uf=str(payload.get("uf") or "").upper()
    if not isinstance(year,int) or not CHAGAS_FIRST_YEAR<=year<=date.today().year or not isinstance(month,int) or not 1<=month<=12:
        raise ValueError(f"Selecione um mês de {CHAGAS_FIRST_YEAR} em diante.")
    if uf not in PREDEFINED_UF_CODES or not re.fullmatch(r"\d{6}",municipality) or municipality[:2]!=PREDEFINED_UF_CODES[uf]:
        raise ValueError("Selecione um município válido.")
    view=str(payload.get("view") or "summary")
    if view not in {"summary","detail"}: raise ValueError("Visão inválida.")
    filters=payload.get("reportFilters") if isinstance(payload.get("reportFilters"),dict) else {}
    basis_values=[str(item) for item in (filters.get("basis") or []) if str(item) in {"notification","residence"}]
    basis="n" if basis_values[:1]==["notification"] else "r"
    raw_management=filters.get("cnesManagementCode") or []
    if isinstance(raw_management,str): raw_management=[raw_management]
    valid_management={"MUNICIPAL","ESTADUAL","DUPLA","NAO_INFORMADA"}
    if not isinstance(raw_management,(list,tuple)) or len(raw_management)>4:
        raise ValueError("O filtro de gestão do CNES é inválido.")
    management_selected={str(value or "").strip().upper() for value in raw_management if str(value or "").strip()}
    if not management_selected.issubset(valid_management):
        raise ValueError("O filtro de gestão contém uma categoria inválida.")
    basis_label="notificação" if basis=="n" else "residência"
    municipality_name=_report_label(payload.get("municipalityName") or "")[:100] or f"Município {municipality}"
    if progress: progress(5,"Preparando as bases de doença de Chagas")
    sources=[_pqavs_source("CHAG",year,uf,progress)]
    chronic_available=year>=CHAGAS_CHRONIC_FIRST_YEAR
    if chronic_available: sources.append(_pqavs_source("DCCR",year,uf,progress))
    if all(item.get("missing") or item.get("future") for item in sources):
        raise ValueError("O DATASUS ainda não publicou os arquivos de doença de Chagas para este período. Isso não significa que houve zero casos.")
    row={"code":str(month),"monthName":PQAVS_MONTHS[month-1],"period":f"{month:02d}/{year}"}
    keys=("acuteNotified","acuteConfirmed","acuteOral","acuteOpen","acuteDeaths","chronicNotified","chronicCardiac","chronicDigestive","chronicBlank","chronicTreated","chronicDeaths")
    row.update({key:0 for key in keys})
    items=[]
    for source in sources:
        bucket=_pqavs_bucket(source,municipality,f"{basis}|{month}")
        for key in keys: row[key]+=int(bucket.get(key) or 0)
        items.extend(bucket.get("items") or [])
    cnes_lookup_failures=0
    chronic_without_unit=sum(1 for item in items if item.get("type")=="C" and not item.get("unit"))
    if management_selected:
        cnes_codes=sorted({item.get("unit") for item in items if re.fullmatch(r"\d{7}",str(item.get("unit") or ""))})
        metadata,_,cnes_lookup_failures=_sinan_cnes_unit_metadata(cnes_codes,year,month,progress)
        items=[item for item in items if item.get("unit") and metadata.get(item["unit"],{}).get("management") in management_selected]
        row.update({key:0 for key in keys})
        for item in items:
            if item.get("type")=="A":
                confirmed=item.get("classification")=="1"
                row["acuteNotified"]+=1
                row["acuteConfirmed"]+=int(confirmed)
                row["acuteOral"]+=int(confirmed and item.get("route")=="5")
                row["acuteOpen"]+=int(item.get("classification")=="")
                row["acuteDeaths"]+=int(confirmed and item.get("evolution")=="2")
            elif item.get("type")=="C":
                form=_chagas_text(item.get("form")); closing=_chagas_text(item.get("closing"))
                row["chronicNotified"]+=1
                row["chronicCardiac"]+=int(form in {"cardiaca leve/moderada","cardiaca avancada"})
                row["chronicDigestive"]+=int(form in {"digestiva","cardiodigestiva"})
                row["chronicBlank"]+=int(form=="")
                row["chronicTreated"]+=int(bool(item.get("treatment")))
                row["chronicDeaths"]+=int(closing=="obito por d. chagas")
    acute_missing=bool(sources[0].get("missing")); chronic_missing=chronic_available and bool(sources[1].get("missing"))
    metric_items=[("acuteNotified","AGUDA · NOTIFICAÇÕES"),("acuteConfirmed","AGUDA · CONFIRMADOS"),("acuteOral","AGUDA · CONFIRMADOS POR VIA ORAL"),("acuteOpen","AGUDA · SEM CLASSIFICAÇÃO FINAL"),("acuteDeaths","AGUDA · ÓBITOS PELO AGRAVO")]
    if chronic_available: metric_items+=[("chronicNotified","CRÔNICA · NOTIFICAÇÕES"),("chronicCardiac","CRÔNICA · FORMA CARDÍACA"),("chronicDigestive","CRÔNICA · DIGESTIVA OU CARDIODIGESTIVA"),("chronicBlank","CRÔNICA · FORMA NÃO PREENCHIDA"),("chronicTreated","CRÔNICA · COM PRESCRIÇÃO DE BNZ/NFX"),("chronicDeaths","CRÔNICA · ÓBITOS POR CHAGAS")]
    def metric(key,label): return {"id":key,"label":label,"metricId":key,"type":"number","decimals":0}
    primary={"id":"month","label":"MÊS DA NOTIFICAÇÃO","kind":"primary","primaryField":"monthName","secondaryField":"period","filterFields":["monthName","period"],"sortField":"code","type":"text","sticky":True}
    columns=[primary,*(metric(key,label) for key,label in metric_items),{"id":"detail","label":"DETALHAR","kind":"action","actionLabel":"Casos →"}]
    deaths=row["acuteDeaths"]+row["chronicDeaths"]
    kpis=[{"label":"AGUDA · NOTIFICAÇÕES","value":{"value":row["acuteNotified"]},"kind":"sum"},{"label":"AGUDA · CONFIRMADOS","value":{"value":row["acuteConfirmed"]},"kind":"sum"},{"label":"CRÔNICA · NOTIFICAÇÕES" if chronic_available else "CRÔNICA · FICHA SÓ A PARTIR DE 2023","value":{"value":row["chronicNotified"]} if chronic_available else {"text":"—"},"kind":"sum" if chronic_available else "text"},{"label":"ÓBITOS POR DOENÇA DE CHAGAS","value":{"value":deaths},"kind":"sum"}]
    notes=[
        f"Município considerado: {basis_label} (troque em Alterar recorte). O mês e o ano usam a data de notificação.",
        "Forma aguda (SINAN): confirmados = classificação final 1; óbitos = confirmados com evolução \"óbito por doença de Chagas aguda\". Via oral = modo provável de infecção 5. Sem classificação final = notificações ainda em investigação.",
    ]
    if chronic_available:
        notes.append("Forma crônica (e-SUS Notifica, ficha disponível desde 6/1/2023): a base pública já vem tratada pelo Ministério da Saúde (sem duplicidades, sem cancelados e sem casos confirmados na fase aguda). Muitas fichas têm a investigação em branco; por isso a coluna de forma não preenchida aparece separada.")
    else:
        notes.append(f"A forma crônica só passou a ser notificada no e-SUS Notifica em 2023; em {year} o relatório mostra apenas a forma aguda.")
    notes.append(f"Fonte: bases públicas nacionais do DATASUS — {_pqavs_source_label(sources)}. Bases preliminares mudam a cada atualização.")
    if acute_missing: notes.append(f"A base da forma aguda de {year} ainda não foi publicada pelo DATASUS; as colunas da forma aguda não representam zero casos.")
    if chronic_missing: notes.append(f"A base da forma crônica de {year} ainda não foi publicada pelo DATASUS; as colunas da forma crônica não representam zero casos.")
    if any(item.get("stale") for item in sources): notes.append("Não foi possível atualizar alguma base agora; o resultado usa a última leitura salva neste computador.")
    if management_selected:
        labels={"MUNICIPAL":"Gestão municipal","ESTADUAL":"Gestão estadual","DUPLA":"Dupla gestão","NAO_INFORMADA":"Gestão não informada"}
        notes.insert(0,"Gestão da unidade notificadora: " + ", ".join(labels[value] for value in sorted(management_selected)) + ". A classificação usa o CNES da competência quando disponível e o cadastro atual como alternativa.")
        notes.append("Registros sem CNES válido ou sem classificação de gestão não entram neste recorte.")
        if chronic_without_unit: notes.append(f"A base pública atual da forma crônica não traz o CNES da unidade notificadora; por isso {chronic_without_unit} notificação(ões) crônica(s) do mês ficaram fora deste recorte de gestão.")
        if cnes_lookup_failures: notes.append(f"O CNES não respondeu para {cnes_lookup_failures} unidade(s); registros sem gestão confirmada foram excluídos do filtro.")
    total=row["acuteNotified"]+row["chronicNotified"]
    applied_filters=[{"label":"Município considerado","value":basis_label}]
    if management_selected: applied_filters.append({"label":"Gestão da unidade notificadora","value":", ".join({"MUNICIPAL":"Municipal","ESTADUAL":"Estadual","DUPLA":"Dupla","NAO_INFORMADA":"Não informada"}[value] for value in sorted(management_selected))})
    result={"ok":True,"report":CHAGAS_REPORT_ID,"view":"summary","flatTable":True,"file":"SINAN · e-SUS Notifica","year":year,"month":month,"uf":uf,"state":PREDEFINED_UF_NAMES[uf],"municipality":municipality_name,"municipalityCode":municipality,"filters":applied_filters,"numerator":row["acuteConfirmed"],"denominator":row["acuteNotified"],"rows":[row],"records":total,"columns":columns,"metrics":[{"id":key,"label":label.capitalize(),"decimals":0} for key,label in metric_items],"kpis":kpis,"notes":notes,"emptyStateMessage":"","cachedAt":time.time()}
    if view=="detail":
        detail=_chagas_detail(items,year,month)
        result.update({key:value for key,value in detail.items() if key!="detailNote"})
        result["notes"]=[detail["detailNote"],*result["notes"]]
        result.update({"view":"detail","establishmentCode":str(month),"establishmentName":f"{month:02d}/{year}"})
    return result

MATERNAL_FILTERS={
    "deathType":({"maternal":"Óbito materno","fetalPerinatal":"Óbito fetal com 22 semanas ou mais","fetalEarly":"Óbito fetal antes de 22 semanas"},"Tipo de óbito"),
    "ageGroup":({"under20":"Menos de 20 anos","20-34":"20 a 34 anos","35+":"35 anos ou mais","unknown":"Não informada"},"Idade da mulher ou da mãe"),
    "deathPlace":({"1":"Hospital","2":"Outro estabelecimento de saúde","3":"Domicílio","4":"Via pública","5":"Outro local","6":"Aldeia indígena","unknown":"Ignorado / não informado"},"Local do óbito"),
    "investigation":({"yes":"Investigado","no":"Sem investigação registrada"},"Investigação"),
}

def _maternal_rate(numerator: int, denominator, scale: int):
    return round(numerator*scale/denominator,1) if denominator else None

def _maternal_detail(items, year: int, month: int):
    """Death records behind one month, by residence; no names, documents or exact dates."""
    names=_pqavs_unit_names([item.get("unit") for item in items],year,month)
    try: municipalities=_sinan_ibge_municipalities()
    except Exception: municipalities={}
    try: cid_names=_sim_cid_names()
    except Exception: cid_names={}
    def place(code): return municipalities.get(code) or (f"Município {code}" if code else "Não informado")
    rows=[]
    for item in items:
        unit=item.get("unit") or ""
        cause=item.get("cause") or ""
        maternal=item.get("type")=="M"
        if maternal:
            age=item.get("age")
            profile=f"Mulher · {age} anos" if age is not None else "Mulher · idade não informada"
            gestation="—"; moment=SIM_MATERNAL_MOMENT.get(item.get("moment") or "",f"Código {item.get('moment')}")
            kind="Óbito materno"
        else:
            age=item.get("motherAge")
            profile=f"Mãe · {age} anos" if age is not None else "Idade da mãe não informada"
            weeks=item.get("weeks"); weight=item.get("weight")
            gestation=(f"{weeks} semanas" if weeks is not None else SIM_GESTATION_BANDS.get(item.get("gestationBand") or "","Não informada"))+(f" · {weight} g" if weight is not None else "")
            moment=SIM_FETAL_MOMENT.get(item.get("moment") or "",f"Código {item.get('moment')}")
            kind="Óbito fetal" + (" · perinatal" if item.get("perinatal") else " · antes de 22 semanas")
        rows.append({"code":str(month),"unitName":names.get(unit) or (f"CNES {unit}" if unit else "Estabelecimento não informado"),"unitCode":f"CNES {unit}" if unit else "","kind":kind,
            "cause":f"{cause} · {cid_names.get(cause) or cid_names.get(cause[:3]) or 'descrição não disponível'}" if cause else "Não informada",
            "profile":profile,"gestation":gestation,"moment":moment,"place":SIM_DEATH_PLACE.get(item.get("place") or "",f"Código {item.get('place')}"),
            "occurrence":place(item.get("occurrence") or ""),"investigation":"Investigado" if item.get("investigated") else "Sem investigação registrada","order":0 if maternal else 1})
    rows.sort(key=lambda row:(row.pop("order"),row["kind"],row["cause"]))
    columns=[
        {"id":"unit","label":"ESTABELECIMENTO DE OCORRÊNCIA","kind":"primary","primaryField":"unitName","secondaryField":"unitCode","filterFields":["unitName","unitCode"],"sortField":"unitName","type":"text","sticky":True},
        {"id":"kind","label":"TIPO DE ÓBITO","field":"kind","type":"text"},
        {"id":"cause","label":"CAUSA BÁSICA · CID-10","field":"cause","type":"text"},
        {"id":"profile","label":"IDADE","field":"profile","type":"text"},
        {"id":"gestation","label":"GESTAÇÃO · PESO","field":"gestation","type":"text"},
        {"id":"moment","label":"MOMENTO DO ÓBITO","field":"moment","type":"text"},
        {"id":"place","label":"LOCAL DO ÓBITO","field":"place","type":"text"},
        {"id":"occurrence","label":"MUNICÍPIO DE OCORRÊNCIA","field":"occurrence","type":"text"},
        {"id":"investigation","label":"INVESTIGAÇÃO","field":"investigation","type":"text"},
    ]
    note="Cada linha é uma declaração de óbito materno ou fetal de residente no município, no mês. Óbitos maternos aparecem primeiro. As bases públicas não trazem nome, documento nem data exata."
    return {"rows":rows,"records":len(rows),"columns":columns,"metrics":[],"detailNote":note,"emptyStateMessage":"Não há óbitos maternos ou fetais de residentes neste mês."}

def _predefined_maternal_impl(payload: dict[str,Any], progress=None):
    year=payload.get("year"); month=payload.get("month"); municipality=str(payload.get("municipalityCode") or "")
    uf=str(payload.get("uf") or "").upper()
    if not isinstance(year,int) or not MATERNAL_FIRST_YEAR<=year<=date.today().year or not isinstance(month,int) or not 1<=month<=12:
        raise ValueError(f"Selecione um mês de {MATERNAL_FIRST_YEAR} em diante.")
    if uf not in PREDEFINED_UF_CODES or not re.fullmatch(r"\d{6}",municipality) or municipality[:2]!=PREDEFINED_UF_CODES[uf]:
        raise ValueError("Selecione um município de residência válido.")
    view=str(payload.get("view") or "summary")
    if view not in {"summary","detail"}: raise ValueError("Visão inválida.")
    municipality_name=_report_label(payload.get("municipalityName") or "")[:100] or f"Município {municipality}"
    raw_filters=payload.get("reportFilters") if isinstance(payload.get("reportFilters"),dict) else {}
    selected={}
    for key,(allowed,_label) in MATERNAL_FILTERS.items():
        values=raw_filters.get(key) or []
        if not isinstance(values,list) or len(values)>20: raise ValueError("Os filtros selecionados são inválidos.")
        clean={str(value).strip() for value in values if str(value).strip()}
        if not clean.issubset(allowed): raise ValueError("Um dos filtros contém uma categoria inválida.")
        if clean: selected[key]=clean
    if progress: progress(5,"Preparando os óbitos maternos, fetais e infantis do SIM")
    sources=[_pqavs_source(prefix,year,uf,progress) for prefix in ("DOMAT","DOFET","DOINF")]
    if all(item.get("missing") or item.get("future") for item in sources):
        raise ValueError("O DATASUS ainda não publicou os arquivos do SIM para este período. Isso não significa que houve zero óbitos.")
    row={"code":str(month),"monthName":PQAVS_MONTHS[month-1],"period":f"{month:02d}/{year}"}
    keys=("maternal","maternalInvestigated","fetal","fetalPerinatal","fetalAntepartum","fetalInvestigated","earlyNeonatal")
    row.update({key:0 for key in keys})
    items=[]
    for source in sources:
        bucket=_pqavs_bucket(source,municipality,f"r|{month}")
        for key in keys: row[key]+=int(bucket.get(key) or 0)
        items.extend(bucket.get("items") or [])
    if selected:
        def item_values(item):
            maternal=item.get("type")=="M"
            age=item.get("age") if maternal else item.get("motherAge")
            place=item.get("place") or ""
            return {"deathType":"maternal" if maternal else "fetalPerinatal" if item.get("perinatal") else "fetalEarly",
                "ageGroup":"unknown" if age is None else "under20" if age<20 else "20-34" if age<35 else "35+",
                "deathPlace":place if place in {"1","2","3","4","5","6"} else "unknown","investigation":"yes" if item.get("investigated") else "no"}
        items=[item for item in items if all(item_values(item)[key] in allowed for key,allowed in selected.items())]
        maternal_items=[item for item in items if item.get("type")=="M"]; fetal_items=[item for item in items if item.get("type")=="F"]
        row.update({"maternal":len(maternal_items),"maternalInvestigated":sum(1 for item in maternal_items if item.get("investigated")),"fetal":len(fetal_items),
            "fetalPerinatal":sum(1 for item in fetal_items if item.get("perinatal")),"fetalAntepartum":sum(1 for item in fetal_items if item.get("moment")=="1"),"fetalInvestigated":sum(1 for item in fetal_items if item.get("investigated"))})
    births=None; births_note=""; sinasc_updated=""
    try:
        if progress: progress(90,"Somando os nascidos vivos do SINASC por residência da mãe")
        sinasc=_sinasc_resident_births(year,progress)
        births=sum(int(item["births"]) for item in sinasc["groups"] if item["municipalityCode"]==municipality and item["month"]==month)
        sinasc_updated=sinasc.get("updatedAt") or ""
    except Exception as exc:
        births_note=f"Os nascidos vivos do SINASC de {year} não puderam ser lidos ({exc}); a razão de mortalidade materna e a taxa perinatal ficam sem cálculo."
    row["perinatal"]=row["fetalPerinatal"]+row["earlyNeonatal"]
    row["births"]=births if births is not None else 0
    perinatal_base=(births or 0)+row["fetalPerinatal"]
    # Births and early neonatal deaths cannot be filtered by these death attributes, so rates are only shown unfiltered.
    rates_allowed=births is not None and not selected
    row["maternalRatio"]=_maternal_rate(row["maternal"],births,100000) if rates_allowed else None
    row["perinatalRate"]=_maternal_rate(row["perinatal"],perinatal_base,1000) if rates_allowed else None
    metric_items=[("births","NASCIDOS VIVOS · RESIDÊNCIA DA MÃE"),("maternal","ÓBITOS MATERNOS"),("maternalInvestigated","MATERNOS INVESTIGADOS"),("fetal","ÓBITOS FETAIS"),("fetalPerinatal","FETAIS ≥ 22 SEMANAS"),("fetalAntepartum","FETAIS ANTES DO PARTO"),("fetalInvestigated","FETAIS INVESTIGADOS"),("earlyNeonatal","ÓBITOS NEONATAIS PRECOCES · 0 A 6 DIAS"),("perinatal","ÓBITOS PERINATAIS")]
    def metric(key,label): return {"id":key,"label":label,"metricId":key,"type":"number","decimals":0}
    primary={"id":"month","label":"MÊS DO ÓBITO","kind":"primary","primaryField":"monthName","secondaryField":"period","filterFields":["monthName","period"],"sortField":"code","type":"text","sticky":True}
    columns=[primary,*(metric(key,label) for key,label in metric_items),
        {"id":"maternalRatio","label":"RMM DO MÊS · POR 100 MIL NV","field":"maternalRatio","type":"number","decimals":1},
        {"id":"perinatalRate","label":"TAXA PERINATAL DO MÊS · POR MIL","field":"perinatalRate","type":"number","decimals":1},
        {"id":"detail","label":"DETALHAR","kind":"action","actionLabel":"Óbitos →"}]
    def rate_value(value,suffix): return {"value":value,"decimals":1,"suffix":suffix} if value is not None else {"text":"—"}
    kpis=[
        {"label":"ÓBITOS MATERNOS","value":{"value":row["maternal"]},"kind":"sum"},
        {"label":"RAZÃO DE MORTALIDADE MATERNA · POR 100 MIL NASCIDOS VIVOS","value":rate_value(row["maternalRatio"],""),"kind":"rate","numeratorField":"maternal","denominatorField":"births","scale":100000,"suffix":""},
        {"label":"ÓBITOS FETAIS","value":{"value":row["fetal"]},"kind":"sum"},
        {"label":"TAXA DE MORTALIDADE PERINATAL · POR MIL","value":rate_value(row["perinatalRate"],""),"kind":"rate","numeratorField":"perinatal","denominatorField":"perinatalBase","scale":1000,"suffix":""},
    ]
    names={source.get("prefix"):source for source in sources}
    notes=[
        "Todos os óbitos e nascimentos são contados pelo município de residência (da falecida, da mãe do natimorto e da mãe do nascido vivo), no mês da data do óbito ou do nascimento.",
        "Óbito materno: declarações do arquivo DOMAT do SIM, com causa básica no capítulo O da CID-10, sem os óbitos maternos tardios (O96) e por sequelas (O97). Razão de mortalidade materna (RMM) = óbitos maternos ÷ nascidos vivos × 100 mil.",
        "Óbito fetal: arquivo DOFET. Período perinatal = 22 semanas completas ou mais; sem semanas informadas, peso de 500 g ou mais; sem os dois, a faixa de gestação. Taxa de mortalidade perinatal = (fetais ≥ 22 semanas + óbitos de 0 a 6 dias, do arquivo DOINF) ÷ (nascidos vivos + fetais ≥ 22 semanas) × mil.",
        "Investigado: no óbito materno, a declaração tem data de investigação ou de conclusão da investigação no SIM; no óbito fetal, também conta a data de conclusão do caso no módulo de investigação de óbito fetal e infantil.",
        "Com poucos nascimentos, a RMM e a taxa perinatal de um mês variam muito. Para avaliar, selecione os 12 meses: os indicadores do topo são calculados sobre o período inteiro.",
        f"Fonte: SIM, arquivos nacionais do DATASUS — {_pqavs_source_label(sources)}; SINASC, CSV anual"+(f" atualizado em {sinasc_updated}" if sinasc_updated else "")+". Bases preliminares mudam a cada atualização.",
    ]
    applied=[{"label":MATERNAL_FILTERS[key][1],"value":", ".join(MATERNAL_FILTERS[key][0][value] for value in sorted(values))} for key,values in selected.items()]
    if selected: notes.append("Filtros aplicados aos óbitos maternos e fetais: "+"; ".join(f"{item['label']}: {item['value']}" for item in applied)+". Nascidos vivos e óbitos de 0 a 6 dias não têm esses atributos; por isso a razão de mortalidade materna e a taxa perinatal não são calculadas com filtros.")
    if births_note: notes.append(births_note)
    for prefix,label in (("DOMAT","óbitos maternos"),("DOFET","óbitos fetais"),("DOINF","óbitos infantis")):
        if (names.get(prefix) or {}).get("missing"): notes.append(f"O arquivo de {label} de {year} ainda não foi publicado pelo DATASUS; essas colunas não representam zero óbitos.")
    if any(item.get("stale") for item in sources): notes.append("Não foi possível atualizar alguma base agora; o resultado usa a última leitura salva neste computador.")
    result={"ok":True,"report":MATERNAL_REPORT_ID,"view":"summary","flatTable":True,"file":"SIM · SINASC","year":year,"month":month,"uf":uf,"state":PREDEFINED_UF_NAMES[uf],"municipality":municipality_name,"municipalityCode":municipality,"filters":applied,"numerator":row["maternal"],"denominator":row["births"] if rates_allowed else 0,"births":row["births"] if rates_allowed else 0,"maternal":row["maternal"],"perinatal":row["perinatal"],"perinatalBase":perinatal_base if rates_allowed else 0,"rows":[row],"records":row["maternal"]+row["fetal"],"columns":columns,"metrics":[{"id":key,"label":label.capitalize(),"decimals":0} for key,label in metric_items],"kpis":kpis,"notes":notes,"emptyStateMessage":"","cachedAt":time.time()}
    if view=="detail":
        detail=_maternal_detail(items,year,month)
        result.update({key:value for key,value in detail.items() if key!="detailNote"})
        result["notes"]=[detail["detailNote"],*result["notes"]]
        result.update({"view":"detail","establishmentCode":str(month),"establishmentName":f"{month:02d}/{year}"})
    return result

def _cnes_st_download(uf: str, year: int, month: int, progress=None, skip_competency_check: bool=False) -> Path | None:
    """Download one validated CNES ST DBC from the public DATASUS FTP."""
    uf=str(uf or "").strip().upper()
    if uf not in PREDEFINED_UF_CODES or not isinstance(year,int) or not 2005<=year<=date.today().year or not isinstance(month,int) or not 1<=month<=12:
        raise ValueError("A competência informada para o CNES é inválida.")
    if not skip_competency_check and month not in _cnes_st_competencies(uf,year): return None
    folder=UPLOADS/".cache"/"cnes-st-files"
    folder.mkdir(parents=True,exist_ok=True)
    name=f"ST{uf}{year%100:02d}{month:02d}.dbc"
    target=folder/name
    metadata=target.with_suffix(".json")
    remote=f"{CNES_ST_DIRECTORY}/{name}"
    from ftplib import error_perm
    with interprocess_lock(target.with_suffix(".lock")):
        ftp=FTP("ftp.datasus.gov.br",timeout=30)
        try:
            ftp.login(); ftp.set_pasv(True)
            try: size=ftp.size(remote)
            except error_perm as exc:
                if "550" in str(exc): return None
                raise
            if size is None or not 64<=size<=128*1024*1024:
                raise ValueError("O arquivo mensal de estabelecimentos do CNES tem tamanho inválido.")
            remote_mtime=""
            try: remote_mtime=ftp.sendcmd("MDTM "+remote).strip().split()[-1]
            except Exception: pass
            saved=cache_read(metadata) or {}
            same_remote_version=saved.get("remoteMtime")==remote_mtime and (bool(remote_mtime) or time.time()-float(saved.get("fetchedAt",0))<12*3600)
            if target.is_file() and target.stat().st_size==size and saved.get("size")==size and same_remote_version:
                if progress: progress(35,f"Arquivo CNES {name} já está salvo neste computador")
                return target
            if progress: progress(20,f"Baixando a competência CNES {month:02d}/{year}")
            fd,temp_name=tempfile.mkstemp(prefix=f"{name}.",suffix=".part",dir=str(folder)); os.close(fd)
            temporary=Path(temp_name)
            try:
                with temporary.open("wb") as stream:
                    ftp.retrbinary("RETR "+remote,stream.write,blocksize=1024*1024)
                if temporary.stat().st_size!=size:
                    raise ValueError("O arquivo CNES chegou incompleto do DATASUS.")
                dbc_header(temporary)
                os.replace(temporary,target)
                cache_write(metadata,{"size":size,"remoteMtime":remote_mtime,"fetchedAt":time.time()},max_bytes=5_000,keep=200)
            finally: temporary.unlink(missing_ok=True)
            return target
        except (OSError,TimeoutError,ValueError) as exc:
            raise ValueError(f"Não foi possível ler a competência {month:02d}/{year} do CNES no DATASUS: {exc}") from exc
        finally:
            try: ftp.close()
            except OSError: pass

def _cnes_st_dbf(dbc: Path, progress=None, required_fields: set[str] | None=None) -> Path:
    dbf=dbc.with_suffix(".dbf")
    fields,records=dbc_header(dbc)
    expected=32+32*len(fields)+1+records*(1+sum(item["length"] for item in fields))+1
    if not dbf.is_file() or dbf.stat().st_mtime_ns<dbc.stat().st_mtime_ns:
        if progress: progress(45,"Preparando a leitura do cadastro mensal do CNES")
        decompress(dbc,expected_size=expected,output_path=dbf)
    count,header,record_len,fieldinfo=dbf_layout(dbf)
    if count!=records or dbf.stat().st_size<32+records*record_len:
        dbf.unlink(missing_ok=True)
        raise ValueError("A leitura do arquivo mensal do CNES ficou incompleta.")
    required=required_fields or {"CNES","CODUFMUN","TPGESTAO","VINC_SUS","QTINST26","COMPETEN"}
    missing=required-set(fieldinfo)
    if missing:
        raise ValueError("O leiaute do arquivo mensal do CNES não contém os campos necessários: "+", ".join(sorted(missing)))
    return dbf

def _cnes_small_hpp_cache_target(year: int, month: int):
    return cache_target("cnes-small-hospitals",{"version":2,"year":year,"month":month})

def _cnes_small_hpp_snapshot_path(year: int, month: int) -> Path:
    if (year,month)!=(2026,9): return Path()
    return ROOT/"relatorios"/"hospitais-pequeno-porte-sem-fins-lucrativos-2026-09.csv"

def _cnes_small_hpp_has_fast_result(year: int, month: int) -> bool:
    snapshot=_cnes_small_hpp_snapshot_path(year,month)
    if snapshot.is_file(): return True
    cached=cache_read(_cnes_small_hpp_cache_target(year,month))
    try:
        return (isinstance(cached,dict) and cached.get("report")==CNES_SMALL_PHILANTHROPIC_HOSPITALS_REPORT_ID
            and isinstance(cached.get("rows"),list) and time.time()-float(cached.get("fetchedAt",0))<7*24*3600)
    except (TypeError,ValueError,OverflowError):
        return False

def _cnes_small_hpp_result(year: int, month: int, rows: list[dict[str,Any]], notes: list[str]):
    rows.sort(key=lambda row:(str(row.get("stateName","")).casefold(),str(row.get("municipalityName","")).casefold(),str(row.get("establishmentName","")).casefold(),str(row.get("cnes",""))))
    states_found=len({row.get("uf") for row in rows if row.get("uf")})
    total_beds=sum(int(row.get("bedsTotal") or 0) for row in rows)
    columns=[
        {"id":"establishment","label":"ESTABELECIMENTO","kind":"primary","primaryField":"establishmentName","secondaryField":"cnes","secondaryPrefix":"CNES ","filterFields":["establishmentName","cnes"],"sortField":"establishmentName","type":"text","sticky":True},
        {"id":"municipality","label":"MUNICÍPIO","field":"municipalityName","filterFields":["municipalityName","municipalityCode"],"type":"text"},
        {"id":"state","label":"UF · ESTADO","field":"stateName","secondaryField":"uf","filterFields":["stateName","uf"],"type":"text"},
        {"id":"unitType","label":"TIPO DE HOSPITAL","field":"unitTypeName","type":"text"},
        {"id":"legalNature","label":"NATUREZA JURÍDICA","field":"legalNatureName","secondaryField":"legalNatureCode","type":"text"},
        {"id":"bedBand","label":"FAIXA DE LEITOS","field":"bedBandName","type":"text"},
        {"id":"bedsSurgical","label":"LEITOS CIRÚRGICOS","field":"bedsSurgical","type":"number","decimals":0},
        {"id":"bedsClinical","label":"LEITOS CLÍNICOS","field":"bedsClinical","type":"number","decimals":0},
        {"id":"bedsComplementary","label":"LEITOS COMPLEMENTARES","field":"bedsComplementary","type":"number","decimals":0},
        {"id":"bedsTotal","label":"TOTAL DE LEITOS","field":"bedsTotal","type":"number","decimals":0,"totalField":"bedsTotal"},
    ]
    return {"ok":True,"report":CNES_SMALL_PHILANTHROPIC_HOSPITALS_REPORT_ID,"view":"summary","flatTable":True,"file":"CNES · ST · Brasil","year":year,"month":month,"uf":"BR","state":"Brasil","municipality":"Brasil","rows":rows,"records":len(rows),"columns":columns,
        "metrics":[{"id":"bedsTotal","label":"Leitos existentes","decimals":0}],
        "kpis":[{"label":"HOSPITAIS NO RECORTE","value":{"value":len(rows)}},{"label":"UFS COM REGISTROS","value":{"value":states_found}},{"label":"LEITOS EXISTENTES","value":{"value":total_beds}},{"label":"MÉDIA DE LEITOS","value":{"value":round(total_beds/len(rows),1) if rows else 0,"decimals":1}}],
        "notes":notes,"emptyStateMessage":"Nenhum hospital atende aos critérios desta competência.","cachedAt":time.time()}

def _cnes_small_hpp_snapshot_rows(year: int, month: int):
    snapshot=_cnes_small_hpp_snapshot_path(year,month)
    if not snapshot.is_file(): return None
    rows=[]
    with snapshot.open("r",encoding="utf-8-sig",newline="") as stream:
        for item in csv.DictReader(stream,delimiter=";"):
            cnes=re.sub(r"\D","",str(item.get("CNES") or ""))
            municipality=re.sub(r"\D","",str(item.get("Código IBGE do município") or ""))
            uf=str(item.get("UF") or "").strip().upper()
            if len(cnes)!=7 or len(municipality)!=6 or uf not in PREDEFINED_UF_CODES: continue
            def count(label):
                try: return max(0,int(float(str(item.get(label) or "0").replace(",","."))))
                except (TypeError,ValueError,OverflowError): return 0
            rows.append({"cnes":cnes,"municipalityCode":municipality,"uf":uf,
                "establishmentName":_report_label(item.get("Estabelecimento") or f"CNES {cnes}")[:180],
                "municipalityName":_report_label(item.get("Município") or f"Município {municipality}")[:100],
                "stateName":_report_label(item.get("Estado") or PREDEFINED_UF_NAMES.get(uf,uf)),
                "unitTypeCode":"05" if str(item.get("Tipo de hospital") or "").strip().casefold()=="hospital geral" else "07",
                "unitTypeName":_report_label(item.get("Tipo de hospital") or "Hospital"),
                "legalNatureGroupName":_report_label(item.get("Grupo da natureza jurídica") or "Entidade sem fins lucrativos"),
                "legalNatureName":_report_label(item.get("Natureza jurídica específica") or "Não informada"),
                "legalNatureCode":re.sub(r"\D","",str(item.get("Código da natureza jurídica") or "")),
                "bedBandName":_report_label(item.get("Faixa de leitos") or "Não informada"),
                "bedBandCode":str(item.get("Código da faixa de leitos") or "").strip(),
                "bedsSurgical":count("Leitos cirúrgicos"),"bedsClinical":count("Leitos clínicos"),
                "bedsComplementary":count("Leitos complementares"),"bedsTotal":count("Total de leitos"),
                "competence":str(item.get("Competência") or f"{month:02d}/{year}").strip()})
    return rows

def _cnes_small_philanthropic_hospitals_report(payload: dict[str,Any], progress=None):
    year=payload.get("year"); month=payload.get("month")
    if not isinstance(year,int) or not 2005<=year<=date.today().year or not isinstance(month,int) or not 1<=month<=12:
        raise ValueError("Selecione uma competência válida do CNES, a partir de 2005.")
    if progress: progress(5,"Preparando o levantamento nacional")
    snapshot_rows=_cnes_small_hpp_snapshot_rows(year,month)
    if snapshot_rows is not None:
        if progress: progress(96,"Carregando o levantamento nacional já preparado")
        result=_cnes_small_hpp_result(year,month,snapshot_rows,[
            f"Fonte: fotografia nacional preparada a partir dos arquivos mensais estaduais ST do CNES/DATASUS, competência {month:02d}/{year}.",
            "Hospitais considerados: tipos CNES 05 (hospital geral) e 07 (hospital especializado). Leitos = soma de QTLEITP1 (cirúrgicos), QTLEITP2 (clínicos) e QTLEITP3 (complementares), leitos existentes cadastrados na competência, sem restringir ao SUS.",
            "O recorte de natureza jurídica usa os códigos do grupo 3 do CNES (entidades sem fins lucrativos) como aproximação operacional de filantrópico. O cadastro mensal não oferece, nesse arquivo, um indicador independente de certificação filantrópica; a lista não confirma CEBAS ou outro certificado.",
            "Os nomes e municípios correspondem à fotografia publicada para esta competência; CNES e município permanecem como identificadores para conferência.",
        ])
        if progress: progress(100,"Levantamento pronto")
        return result
    result_target=_cnes_small_hpp_cache_target(year,month)
    cached=cache_read(result_target)
    try:
        if (isinstance(cached,dict) and cached.get("report")==CNES_SMALL_PHILANTHROPIC_HOSPITALS_REPORT_ID
            and isinstance(cached.get("rows"),list) and time.time()-float(cached.get("fetchedAt",0))<7*24*3600):
            if progress: progress(100,"Reutilizando o levantamento salvo neste computador")
            return cached
    except (TypeError,ValueError,OverflowError):
        pass
    available=_cnes_st_national_competencies(year)
    if month not in available:
        raise ValueError(f"A competência {month:02d}/{year} ainda não está publicada para todas as unidades da Federação no CNES.")
    states=sorted(PREDEFINED_UF_CODES)
    if progress: progress(5,"Localizando os 27 arquivos estaduais do CNES")
    downloads={}
    failures=[]
    with ThreadPoolExecutor(max_workers=5,thread_name_prefix="cnes-st-national") as executor:
        futures={executor.submit(_cnes_st_download,uf,year,month,None,True):uf for uf in states}
        completed=0
        for future in as_completed(futures):
            uf=futures[future]; completed+=1
            try:
                path=future.result()
                if path is None: failures.append(uf)
                else: downloads[uf]=path
            except Exception as exc:
                failures.append(uf)
                if progress: progress(min(30,8+int(22*completed/max(1,len(states)))),f"Baixando arquivos CNES · {completed} de {len(states)} UFs")
            if progress and (completed%2==0 or completed==len(states)):
                progress(min(32,7+int(25*completed/max(1,len(states)))),f"Conferindo arquivos CNES · {completed} de {len(states)} UFs")
    if failures:
        raise RuntimeError("Não foi possível obter os arquivos CNES de todas as UFs ("+", ".join(sorted(failures))+"), então o levantamento nacional ficou incompleto. Tente novamente quando o DATASUS estiver disponível.")

    required={"CNES","CODUFMUN","TP_UNID","NAT_JUR","QTLEITP1","QTLEITP2","QTLEITP3","COMPETEN"}
    found={}; scanned=0
    def bed_count(value):
        try: return max(0,int(float(str(value or "0").replace(",","."))))
        except (TypeError,ValueError,OverflowError): return 0
    for index,uf in enumerate(states,1):
        dbf=_cnes_st_dbf(downloads[uf],progress=None,required_fields=required)
        fields=["CNES","CODUFMUN","TP_UNID","NAT_JUR","QTLEITP1","QTLEITP2","QTLEITP3","COMPETEN"]
        for raw_code,raw_municipality,raw_type,raw_nature,raw_surgical,raw_clinical,raw_complementary,raw_competence in iter_dbf_fields(dbf,fields):
            scanned+=1
            unit_type=re.sub(r"\D","",str(raw_type or "")).zfill(2)
            if unit_type not in {"05","07"}: continue
            nature=re.sub(r"\D","",str(raw_nature or ""))
            if len(nature)!=4 or not nature.startswith("3"): continue
            surgical=bed_count(raw_surgical); clinical=bed_count(raw_clinical); complementary=bed_count(raw_complementary)
            total=surgical+clinical+complementary
            if not 5<=total<=30: continue
            code=re.sub(r"\D","",str(raw_code or ""))
            municipality=re.sub(r"\D","",str(raw_municipality or ""))
            if len(code)>7 or not code or len(municipality)!=6: continue
            code=code.zfill(7)
            if str(raw_competence or "").strip() and str(raw_competence).strip()!=f"{year:04d}{month:02d}": continue
            found.setdefault(code,{"cnes":code,"municipalityCode":municipality,"uf":uf,"unitTypeCode":unit_type,"legalNatureCode":nature,
                "bedsSurgical":surgical,"bedsClinical":clinical,"bedsComplementary":complementary,"bedsTotal":total})
        if progress: progress(min(76,33+int(43*index/max(1,len(states)))),f"Lendo a estrutura hospitalar · {index} de {len(states)} UFs · {scanned:,} registros".replace(",","."))

    rows=list(found.values())
    if progress: progress(78,f"Completando nomes de {len(rows):,} hospitais pelo cadastro público do CNES".replace(",","."))
    names,lookup_failures=_sinasc_maternity_names([row["cnes"] for row in rows])
    try: municipalities=_sinan_ibge_municipalities()
    except Exception: municipalities={}
    legal_nature_names={
        "3069":"Fundação Privada",
        "3077":"Serviço Social Autônomo",
        "3131":"Entidade Sindical",
        "3301":"Organização Social (OS)",
        "3999":"Associação Privada",
    }
    legal_nature_ascii_labels={"3069":"Fundacao Privada","3077":"Servico Social Autonomo","3131":"Entidade Sindical","3301":"Organizacao Social (OS)","3999":"Associacao Privada"}
    for cnv_path in (UPLOADS/"DEFINICOES"/"SIH"/"referencias"/"CNV"/"natjur.cnv",UPLOADS/"DEFINICOES"/"SIA"/"referencias"/"CNV"/"natjur.cnv"):
        try: cnv_lines=cnv_path.read_text(encoding="cp1252",errors="replace").splitlines()
        except OSError: continue
        for line in cnv_lines:
            match=re.match(r"^\s*\d+\s+\d+\s+\d{3}-\d\s+(.+?)\s+(\d{4})\s*$",line)
            if match and match.group(2).startswith("3"):
                label=match.group(1).strip()
                if label.startswith("- "): label=label[2:].strip()
                code=match.group(2)
                if label and label.casefold()!=legal_nature_ascii_labels.get(code,"").casefold(): legal_nature_names[code]=label
        if cnv_lines: break
    for row in rows:
        row["establishmentName"]=_report_label(names.get(row["cnes"]) or f"CNES {row['cnes']}")[:180]
        row["municipalityName"]=_report_label(municipalities.get(row["municipalityCode"]) or f"Município {row['municipalityCode']}")[:100]
        row["stateName"]=PREDEFINED_UF_NAMES.get(row["uf"],row["uf"])
        row["unitTypeName"]={"05":"Hospital geral","07":"Hospital especializado"}[row["unitTypeCode"]]
        row["legalNatureGroupName"]="Entidade sem fins lucrativos"
        row["legalNatureName"]=legal_nature_names.get(row["legalNatureCode"],f"Natureza jurídica {row['legalNatureCode']}")
        row["bedBandCode"]="5-9" if row["bedsTotal"]<=9 else "10-19" if row["bedsTotal"]<=19 else "20-30"
        row["bedBandName"]={"5-9":"5 a 9 leitos","10-19":"10 a 19 leitos","20-30":"20 a 30 leitos"}[row["bedBandCode"]]
        row["competence"]=f"{month:02d}/{year}"
    notes=[
        f"Fonte: arquivos mensais estaduais ST do CNES/DATASUS, competência {month:02d}/{year}; os 27 arquivos foram verificados antes do cálculo.",
        "Hospitais considerados: tipos CNES 05 (hospital geral) e 07 (hospital especializado). Leitos = soma de QTLEITP1 (cirúrgicos), QTLEITP2 (clínicos) e QTLEITP3 (complementares), leitos existentes cadastrados na competência, sem restringir ao SUS.",
        "O recorte de natureza jurídica usa os códigos do grupo 3 do CNES (entidades sem fins lucrativos) como aproximação operacional de filantrópico. O cadastro mensal não oferece, nesse arquivo, um indicador independente de certificação filantrópica; a lista não confirma CEBAS ou outro certificado.",
        f"Os nomes são consultados no cadastro público atual do CNES e podem diferir do nome registrado em {month:02d}/{year}. CNES e município permanecem como identificadores para conferência.",
    ]
    if lookup_failures: notes.append(f"O serviço de nomes do CNES não respondeu para {lookup_failures} estabelecimento(s); nesses casos o código CNES aparece como identificação.")
    if progress: progress(98,"Concluindo o levantamento nacional")
    result=_cnes_small_hpp_result(year,month,rows,notes)
    cache_write(result_target,{**result,"fetchedAt":time.time()},max_bytes=15_000_000,keep=24)
    return result

def _cnes_vaccine_room_report(payload: dict[str,Any], progress=None):
    year=payload.get("year"); month=payload.get("month")
    uf=str(payload.get("uf") or "").strip().upper()
    municipality=str(payload.get("municipalityCode") or "")
    if not isinstance(year,int) or not 2005<=year<=date.today().year or not isinstance(month,int) or not 1<=month<=12:
        raise ValueError("Selecione uma competência válida do CNES, a partir de 2005.")
    if uf not in PREDEFINED_UF_CODES or not re.fullmatch(r"\d{6}",municipality) or municipality[:2]!=PREDEFINED_UF_CODES[uf]:
        raise ValueError("Selecione um município válido para consultar as salas de imunização.")
    raw_filters=payload.get("reportFilters") if isinstance(payload.get("reportFilters"),dict) else {}
    raw_management=raw_filters.get("cnesManagement") or []
    if isinstance(raw_management,str): raw_management=[raw_management]
    allowed={"MUNICIPAL","ESTADUAL","DUPLA","NAO_INFORMADA"}
    if not isinstance(raw_management,(list,tuple)) or len(raw_management)>4:
        raise ValueError("O filtro de gestão do CNES é inválido.")
    selected={str(value or "").strip().upper() for value in raw_management if str(value or "").strip()}
    if not selected.issubset(allowed): raise ValueError("O filtro de gestão contém uma categoria inválida.")
    if progress: progress(8,"Consultando competências oficiais do CNES")
    dbc=_cnes_st_download(uf,year,month,progress)
    if dbc is None:
        return {"ok":True,"report":CNES_VACCINE_ROOMS_REPORT_ID,"view":"summary","flatTable":True,"file":"CNES · ST","year":year,"month":month,"uf":uf,"state":PREDEFINED_UF_NAMES[uf],"municipality":_report_label(payload.get("municipalityName") or "")[:100],"municipalityCode":municipality,"rows":[],"records":0,"columns":[],"metrics":[],"kpis":[],"notes":[],"emptyStateMessage":f"A competência {month:02d}/{year} ainda não está publicada no DATASUS/CNES."}
    dbf=_cnes_st_dbf(dbc,progress)
    if progress: progress(58,"Lendo as instalações cadastradas no município")
    selected_rows=[]; processed=[0]
    for cnes,location,management,sus,room_count,competence in iter_dbf_fields(dbf,["CNES","CODUFMUN","TPGESTAO","VINC_SUS","QTINST26","COMPETEN"],pre_filter=("CODUFMUN",municipality),processed_counter=processed):
        code=re.sub(r"\D","",str(cnes or ""))
        if not code or len(code)>7: continue
        code=code.zfill(7)
        try: rooms=max(0,int(float(str(room_count or "0").replace(",","."))))
        except (TypeError,ValueError): rooms=0
        if rooms<=0: continue
        manager=_normalize_cnes_management(management)
        if selected and manager not in selected: continue
        sus_code=str(sus or "").strip().upper()
        sus_label={"S":"Sim","N":"Não","1":"Sim","0":"Não"}.get(sus_code,"Não informado")
        selected_rows.append({"cnes":code,"code":code,"establishmentName":f"CNES {code}","neighborhood":"Não informado no CNES","managementCode":manager,
            "managementName":{"MUNICIPAL":"Municipal","ESTADUAL":"Estadual","DUPLA":"Dupla","NAO_INFORMADA":"Não informada"}[manager],
            "susLink":sus_label,"vaccineRoomCount":rooms,"competence":f"{month:02d}/{year}"})
    if progress: progress(75,"Completando nomes e bairros pelo cadastro público do CNES")
    names,lookup_failures,neighborhoods=_sinasc_maternity_names([row["cnes"] for row in selected_rows],include_neighborhood=True)
    for row in selected_rows:
        row["establishmentName"]=names.get(row["cnes"]) or f"CNES {row['cnes']}"
        row["neighborhood"]=neighborhoods.get(row["cnes"]) or "Não informado no CNES"
    selected_rows.sort(key=lambda row:(row["establishmentName"].casefold(),row["cnes"]))
    municipality_name=_report_label(payload.get("municipalityName") or "")[:100] or f"Município {municipality}"
    notes=["Fonte estrutural: arquivo mensal ST do CNES, filtrado pelo município e pelo código de instalação 26 (sala de imunização). O nome e o bairro vêm do cadastro público atual do CNES.",
        "O quantitativo representa salas cadastradas na competência; não confirma funcionamento, equipe, estoque, horário ou disponibilidade de vacinação.",
        "A gestão e o vínculo SUS vêm do arquivo da competência. O nome e o bairro são atributos do cadastro atual e podem ter mudado desde o período consultado."]
    if selected: notes.insert(0,"Filtro de gestão aplicado conforme o cadastro CNES da competência selecionada.")
    if lookup_failures: notes.append("Alguns nomes ou bairros não responderam nesta consulta; o código CNES permanece disponível na tabela.")
    columns=[
        {"id":"establishment","label":"ESTABELECIMENTO","kind":"primary","primaryField":"establishmentName","secondaryField":"cnes","secondaryPrefix":"CNES ","filterFields":["establishmentName","cnes"],"sortField":"establishmentName","type":"text","sticky":True},
        {"id":"neighborhood","label":"BAIRRO DA UNIDADE","field":"neighborhood","type":"text"},
        {"id":"management","label":"GESTÃO · COMPETÊNCIA","field":"managementName","type":"text"},
        {"id":"sus","label":"VÍNCULO SUS","field":"susLink","type":"text"},
        {"id":"rooms","label":"SALAS DE IMUNIZAÇÃO CADASTRADAS","field":"vaccineRoomCount","type":"number","decimals":0,"totalField":"vaccineRoomCount"},
    ]
    if progress: progress(96,"Concluindo o painel de estrutura vacinal")
    return {"ok":True,"report":CNES_VACCINE_ROOMS_REPORT_ID,"view":"summary","flatTable":True,"file":dbc.name,"year":year,"month":month,"uf":uf,"state":PREDEFINED_UF_NAMES[uf],"municipality":municipality_name,"municipalityCode":municipality,
        "rows":selected_rows,"records":len(selected_rows),"columns":columns,"metrics":[{"id":"vaccineRoomCount","label":"Salas de imunização cadastradas","decimals":0}],
        "kpis":[{"label":"UNIDADES COM SALA DE IMUNIZAÇÃO","value":{"value":len(selected_rows)}},{"label":"SALAS CADASTRADAS NA COMPETÊNCIA","value":{"value":sum(row["vaccineRoomCount"] for row in selected_rows)}},{"label":"UNIDADES COM VÍNCULO SUS","value":{"value":sum(row["susLink"]=="Sim" for row in selected_rows)}}],
        "notes":notes,"emptyStateMessage":"Não há unidades com sala de imunização cadastrada para este município e competência, com os filtros selecionados.","cachedAt":time.time()}

PNI_REPORT_ID="pqavs-cobertura-vacinal"
PNI_FACILITY_REPORT_ID="pqavs-aplicacoes-estabelecimento"
PNI_FIRST_YEAR=2026
PNI_COVERAGE_GOAL=95
# PQA-VS 2025, indicador 4 (Portaria GM/MS nº 6.878/2025, Anexo II): última dose do esquema
# aplicada em crianças de até 1 ano, por residência, sobre os nascidos vivos do SINASC.
PNI_INDICATOR_VACCINES=(
    {"key":"penta","label":"Pentavalente · 3ª dose","short":"PENTA 3ª","codes":{"42","29","43"},"dose":"3"},
    {"key":"polio","label":"Poliomielite · 3ª dose","short":"POLIO 3ª","codes":{"22","43"},"dose":"3"},
    {"key":"pneumo","label":"Pneumocócica 10-valente · 2ª dose","short":"PNEUMO 10 2ª","codes":{"26"},"dose":"2"},
    {"key":"scr","label":"Tríplice viral · 1ª dose","short":"TRÍPLICE VIRAL 1ª","codes":{"24"},"dose":"1"},
)
PNI_INDICATOR_AGES={"0","1"}
PNI_AGE_GROUPS=(("under1","MENORES DE 1 ANO",{"0"}),("one","1 ANO",{"1"}),("twoToFour","2 A 4 ANOS",{"2","3","4"}),("fiveToNineteen","5 A 19 ANOS",{str(age) for age in range(5,20)}))

def _pni_manifest(year: int):
    """Manifesto do ano na release de dados; usa a última cópia salva se o GitHub falhar."""
    from pni_source import fetch_manifest, PniSourceError
    target=cache_target("pni_manifest",{"version":2,"year":year})
    with interprocess_lock(target.with_suffix(".lock")):
        cached=cache_read(target)
        if isinstance(cached,dict) and isinstance(cached.get("manifest"),dict) and time.time()-float(cached.get("fetched_at",0))<6*3600:
            return cached["manifest"],False
        try:
            manifest=fetch_manifest(year)
        except PniSourceError as exc:
            if isinstance(cached,dict) and isinstance(cached.get("manifest"),dict): return cached["manifest"],True
            raise ValueError(str(exc)) from exc
        if manifest is None:
            raise ValueError(f"Os totais do PNI de {year} ainda não foram publicados para o TabulaSUS.")
        cache_write(target,{"fetched_at":time.time(),"manifest":manifest},max_bytes=4_000_000,keep=6)
        return manifest,False

def _pni_month_data(year: int, month: int, uf: str, municipality: str, processed_at: str):
    from pni_source import fetch_municipality, PniSourceError
    target=cache_target("pni_municipio",{"version":2,"year":year,"month":month,"municipality":municipality,"processed":processed_at})
    with interprocess_lock(target.with_suffix(".lock")):
        cached=cache_read(target)
        if isinstance(cached,dict) and "data" in cached and isinstance(cached.get("dictionaries"),dict):
            return cached["data"],cached["dictionaries"]
        try:
            data,dictionaries=fetch_municipality(year,month,uf,municipality)
        except PniSourceError as exc:
            raise ValueError(str(exc)) from exc
        cache_write(target,{"data":data,"dictionaries":dictionaries},max_bytes=16_000_000,keep=200)
        return data,dictionaries

def _pni_sinasc_incomplete_from(groups) -> int:
    """Primeiro mês em que o SINASC preliminar ainda está incompleto (13 = todos completos).

    A base do ano corrente chega aos poucos: o último mês publicado costuma ter só parte dos
    nascimentos. Um mês com menos de 80% da média nacional dos meses anteriores é tratado
    como incompleto, assim como todos os seguintes.
    """
    totals=[0]*13
    for item in groups: totals[int(item["month"])]+=int(item["births"])
    previous=[]
    for month in range(1,13):
        if totals[month]==0 or (len(previous)>=2 and totals[month]<0.8*sum(previous)/len(previous)): return month
        previous.append(totals[month])
    return 13

def _pni_detail(data, dictionaries, year: int, month: int):
    """Todas as vacinas e doses de residentes no mês, por faixa de idade."""
    vaccines=dictionaries.get("vacina") or {}; doses=dictionaries.get("dose") or {}
    indicator={(code,item["dose"]) for item in PNI_INDICATOR_VACCINES for code in item["codes"]}
    groups={}
    for vaccine,dose,age,_sex,_condition,outside,count in (data or {}).get("cobertura") or []:
        row=groups.get((vaccine,dose))
        if row is None:
            info=vaccines.get(vaccine) or {}
            row=groups[(vaccine,dose)]={"code":str(month),"vaccineName":info.get("sigla") or f"Vacina {vaccine}","vaccineDetail":(info.get("nome") or "")[:120],
                "dose":doses.get(dose) or (f"Dose {dose}" if dose else "Dose não informada"),"indicator":"Sim" if (vaccine,dose) in indicator else "Não",
                **{key:0 for key,_label,_ages in PNI_AGE_GROUPS},"adults":0,"unknownAge":0,"total":0,"outside":0}
        count=int(count)
        for key,_label,ages in PNI_AGE_GROUPS:
            if age in ages: row[key]+=count; break
        else:
            if age=="ign": row["unknownAge"]+=count
            else: row["adults"]+=count
        row["total"]+=count
        if outside: row["outside"]+=count
    rows=sorted(groups.values(),key=lambda row:(row["indicator"]!="Sim",-row["total"],row["vaccineName"],row["dose"]))
    for row in rows: row["outsideShare"]=_pqavs_percent(row["outside"],row["total"])
    columns=[
        {"id":"vaccine","label":"VACINA","kind":"primary","primaryField":"vaccineName","secondaryField":"vaccineDetail","filterFields":["vaccineName","vaccineDetail"],"sortField":"vaccineName","type":"text","sticky":True},
        {"id":"dose","label":"DOSE","field":"dose","type":"text"},
        {"id":"indicator","label":"ENTRA NO INDICADOR 4","field":"indicator","type":"text"},
        *({"id":key,"label":label,"field":key,"type":"number","decimals":0} for key,label,_ages in PNI_AGE_GROUPS),
        {"id":"adults","label":"20 ANOS OU MAIS","field":"adults","type":"number","decimals":0},
        {"id":"total","label":"TODAS AS IDADES","field":"total","type":"number","decimals":0},
        {"id":"outsideShare","label":"% APLICADAS EM OUTRO MUNICÍPIO","field":"outsideShare","type":"number","decimals":1},
    ]
    note="Cada linha é uma vacina e dose aplicada em moradores do município, no mês, por idade na data da vacinação. As vacinas que entram no indicador 4 aparecem primeiro; a idade só conta para o indicador até 1 ano."
    return {"rows":rows,"records":sum(row["total"] for row in rows),"columns":columns,"metrics":[],"detailNote":note,"emptyStateMessage":"Não há doses registradas para moradores deste município neste mês."}

def _pni_facility_age_band(value: str) -> str:
    value=str(value or "").strip().lower()
    if value in {"", "ign", "99", "na", "não informado"}: return "Não informada"
    if value=="80+": return "80 anos ou mais"
    range_match=re.fullmatch(r"(\d{1,3})\s*[-–]\s*(\d{1,3})",value)
    if range_match:
        start,end=(int(range_match.group(1)),int(range_match.group(2)))
        if (start,end)==(20,29): return "20 a 29 anos"
        if (start,end)==(30,39): return "30 a 39 anos"
        if (start,end)==(40,49): return "40 a 49 anos"
        if (start,end)==(50,59): return "50 a 59 anos"
        if (start,end)==(60,69): return "60 a 69 anos"
        if (start,end)==(70,79): return "70 a 79 anos"
        return f"{start} a {end} anos"
    if not value.isdigit(): return "Não informada"
    years=int(value)
    if years<=4: return "0 a 4 anos"
    if years<=9: return "5 a 9 anos"
    if years<=14: return "10 a 14 anos"
    if years<=19: return "15 a 19 anos"
    if years>=80: return "80 anos ou mais"
    decade=years//10*10
    return f"{decade} a {decade+9} anos"


def _pni_establishment_report(data, dictionaries, year: int, month: int, uf: str, municipality: str, municipality_name: str, stale: bool=False, published: bool=True, month_info: dict | None=None, management_selected: set[str] | None=None, progress=None):
    """Doses registradas por unidade, preservando dimensões disponíveis no pacote PNI."""
    try: data_format=int((data or {}).get("formato") or (month_info or {}).get("formato") or 1)
    except (TypeError,ValueError): data_format=1
    age_available=data_format>=2
    sex_available=data_format>=3
    race_available=data_format>=3
    rows=[]
    notes=[]
    lookup_failures=0
    if not published:
        notes.append(f"Os totais de {PQAVS_MONTHS[month-1].lower()} de {year} ainda não estão disponíveis no conjunto do PNI.")
    elif data:
        vaccines=dictionaries.get("vacina") or {}
        doses=dictionaries.get("dose") or {}
        strategies=dictionaries.get("estrategia") or {}
        indicator={(code,item["dose"]) for item in PNI_INDICATOR_VACCINES for code in item["codes"]}
        for raw in data.get("producao") or []:
            expected=9 if data_format>=3 else 7 if age_available else 6
            if not isinstance(raw,list) or len(raw)<expected:
                raise ValueError("Os totais do PNI por estabelecimento estão incompletos. Atualize os dados e tente novamente.")
            if data_format>=3:
                cnes,vaccine,dose,age,sex,race,strategy,residence,count=raw[:9]
                age=str(age or "").strip()
                sex=str(sex or "").strip().upper()
                race=str(race or "").strip().zfill(2) if str(race or "").strip().isdigit() else ""
                sex_label={"M":"Masculino","F":"Feminino"}.get(sex,"Ignorado / não informado")
                race_label={"01":"Branca","02":"Preta","03":"Amarela","04":"Parda","05":"Indígena","99":"Ignorada"}.get(race,"Não informada")
            elif age_available:
                cnes,vaccine,dose,age,strategy,residence,count=raw[:7]
                age=str(age or "").strip()
                sex_label="Não discriminado neste pacote"
                race_label="Não discriminada neste pacote"
            else:
                cnes,vaccine,dose,strategy,residence,count=raw[:6]
                age=""
                sex_label="Não discriminado neste pacote"
                race_label="Não discriminada neste pacote"
            age_group=_pni_facility_age_band(age) if age_available else "Todas as idades · não discriminadas"
            cnes=re.sub(r"\D","",str(cnes or ""))
            if cnes and len(cnes)<=7: cnes=cnes.zfill(7)
            vaccine=str(vaccine or "")
            dose=str(dose or "")
            strategy=str(strategy or "")
            try: residence=int(residence)
            except (TypeError,ValueError): residence=-1
            try: count=max(0,int(count or 0))
            except (TypeError,ValueError): raise ValueError("Os totais do PNI têm uma quantidade de doses inválida.")
            info=vaccines.get(vaccine) or {}
            origin={1:"Residente no município",0:"Residente em outro município",-1:"Residência não identificada"}.get(residence,"Residência não identificada")
            scheme_match=(vaccine,dose) in indicator
            indicator_status=("Não" if not scheme_match else "Não validável · idade não informada" if not age_available or age in {"", "ign"} else "Sim" if age in PNI_INDICATOR_AGES else "Não")
            rows.append({
                "cnes":cnes,
                "establishmentName":"Estabelecimento sem CNES informado" if not cnes else f"CNES {cnes}",
                "facilityNeighborhood":"Não informado",
                "vaccineName":str(info.get("nome") or info.get("sigla") or f"Vacina {vaccine}")[:180],
                "vaccineCode":vaccine,
                "doseName":str(doses.get(dose) or (f"Dose {dose}" if dose else "Dose não informada"))[:100],
                "ageGroup":age_group,
                "sex":sex_label,
                "race":race_label,
                "strategyName":str(strategies.get(strategy) or (f"Estratégia {strategy}" if strategy else "Não informada"))[:120],
                "residenceOrigin":origin,
                "indicator4":indicator_status,
                "doses":count,
            })
        if progress: progress(84,"Identificando as unidades no CNES")
        names,lookup_failures,neighborhoods,management_by_cnes,management_updated=_sinasc_maternity_names(
            [row["cnes"] for row in rows if row["cnes"]],include_neighborhood=True,include_management=True
        )
        if management_selected and lookup_failures:
            raise RuntimeError("Não foi possível consultar a gestão atual no CNES para todas as unidades. Tente novamente quando o cadastro estiver disponível.")
        for row in rows:
            if row["cnes"]:
                row["establishmentName"]=names.get(row["cnes"]) or f"CNES {row['cnes']}"
                row["facilityNeighborhood"]=neighborhoods.get(row["cnes"]) or "Não informado no CNES"
                row["cnesManagementCode"]=management_by_cnes.get(row["cnes"])
                row["cnesManagementName"]={"MUNICIPAL":"Gestão municipal","ESTADUAL":"Gestão estadual","DUPLA":"Dupla gestão","NAO_INFORMADA":"Gestão não informada no CNES"}.get(row["cnesManagementCode"],"Gestão não consultada")
                row["cnesManagementUpdatedAt"]=management_updated.get(row["cnes"],"")
        if management_selected:
            rows=[row for row in rows if row.get("cnesManagementCode") in management_selected]
        rows.sort(key=lambda row:(row["establishmentName"].casefold(),row["vaccineName"].casefold(),row["doseName"].casefold(),row["strategyName"].casefold(),row["residenceOrigin"]))
    if published and not rows:
        notes.insert(0,f"Não há aplicações compatíveis registradas em {PQAVS_MONTHS[month-1].lower()} de {year} no município selecionado.")
    if published and age_available:
        notes.append("A tabela reúne aplicações de todas as idades, agrupadas pela unidade aplicadora. A faixa etária agrupa a idade registrada em anos completos.")
    elif published:
        notes.append("Este pacote reúne aplicações de todas as idades, sem discriminar a idade por unidade.")
    if published and sex_available:
        notes.append("Sexo e raça/cor são dimensões agregadas do registro PNI. Os dados não identificam pessoas.")
    elif published:
        notes.append("Sexo e raça/cor ainda não são discriminados na versão do pacote disponível para esta competência.")
    notes.append("Esta é uma tabela de produção, não de cobertura por unidade. A cobertura oficial usa o município de residência e nascidos vivos do SINASC; a base não fornece denominador equivalente por CNES.")
    notes.append("O bairro exibido é o endereço cadastral da unidade no CNES; o arquivo do PNI não informa o bairro de residência do usuário. A residência distingue moradores do município, moradores de outros municípios e residência não identificada.")
    notes.append("A gestão exibida e usada no filtro vem do cadastro atual do CNES; ela pode diferir da situação da unidade na competência da aplicação.")
    if management_selected:
        management_labels={"MUNICIPAL":"Gestão municipal","ESTADUAL":"Gestão estadual","DUPLA":"Dupla gestão","NAO_INFORMADA":"Gestão não informada no CNES"}
        chosen=[management_labels[value] for value in sorted(management_selected)]
        notes.insert(0,"Filtro de gestão atual do CNES: " + ", ".join(chosen) + ".")
    if lookup_failures: notes.append("Alguns nomes não puderam ser confirmados no CNES nesta consulta; nesses casos, o código CNES permanece visível.")
    if stale: notes.append("A release de dados não respondeu; foi usada a lista de competências já armazenada neste computador.")
    if month_info:
        processed=str(month_info.get("processado_em") or "")[:10]
        if processed: notes.append(f"Totais mensais do PNI atualizados em {processed}.")
    columns=[
        {"id":"establishment","label":"ESTABELECIMENTO APLICADOR","kind":"primary","primaryField":"establishmentName","secondaryField":"cnes","secondaryPrefix":"CNES ","filterFields":["establishmentName","cnes"],"sortField":"establishmentName","type":"text","sticky":True},
        {"id":"vaccine","label":"VACINA · DOSE","field":"vaccineName","type":"text"},
        {"id":"doses","label":"DOSES APLICADAS","field":"doses","metricId":"doses","type":"number","decimals":0},
    ]
    empty_message=(f"Os totais de {PQAVS_MONTHS[month-1].lower()} de {year} ainda não estão disponíveis no conjunto do PNI." if not published else f"Não há aplicações compatíveis registradas em {PQAVS_MONTHS[month-1].lower()} de {year} no município selecionado.")
    return {"ok":True,"report":PNI_FACILITY_REPORT_ID,"view":"summary","flatTable":True,"facilityAgeAvailable":age_available,"facilitySexAvailable":sex_available,"facilityRaceAvailable":race_available,"facilityFormat":data_format,"facilityDataPublished":published,"facilityCompatible":True,
        "file":"PNI · CNES","year":year,"month":month,"uf":uf,"state":PREDEFINED_UF_NAMES[uf],"municipality":municipality_name,"municipalityCode":municipality,
        "filters":[{"label":"Gestão atual · CNES","value":", ".join({"MUNICIPAL":"Municipal","ESTADUAL":"Estadual","DUPLA":"Dupla","NAO_INFORMADA":"Não informada"}[value] for value in sorted(management_selected or set()))}] if management_selected else [],"rows":rows,"records":sum(row["doses"] for row in rows),"columns":columns,"metrics":[{"id":"doses","label":"Doses aplicadas","decimals":0}],
        "notes":notes,"emptyStateMessage":empty_message,"cachedAt":time.time()}

def _predefined_pni_impl(payload: dict[str,Any], progress=None, report_id: str=PNI_REPORT_ID):
    year=payload.get("year"); month=payload.get("month"); municipality=str(payload.get("municipalityCode") or "")
    uf=str(payload.get("uf") or "").upper()
    if not isinstance(year,int) or not PNI_FIRST_YEAR<=year<=date.today().year or not isinstance(month,int) or not 1<=month<=12:
        raise ValueError(f"Os totais do PNI estão disponíveis a partir de {PNI_FIRST_YEAR}.")
    if uf not in PREDEFINED_UF_CODES or not re.fullmatch(r"\d{6}",municipality) or municipality[:2]!=PREDEFINED_UF_CODES[uf]:
        raise ValueError("Selecione um município válido para o relatório.")
    view=str(payload.get("view") or "summary")
    if view not in {"summary","detail"}: raise ValueError("Visão inválida.")
    municipality_name=_report_label(payload.get("municipalityName") or "")[:100] or f"Município {municipality}"
    if progress: progress(5,"Consultando os totais do PNI publicados para o TabulaSUS")
    manifest,stale=_pni_manifest(year)
    month_info=(manifest.get("meses") or {}).get(str(month))
    if isinstance(month_info,dict) and not month_info.get("formato"):
        month_info={**month_info,"formato":manifest.get("formato")}
    notes=[]
    data=None; dictionaries={}
    if month_info:
        if progress: progress(30,f"Lendo as doses de {municipality_name} em {PQAVS_MONTHS[month-1].lower()} de {year}")
        data,dictionaries=_pni_month_data(year,month,uf,municipality,str(month_info.get("processado_em") or ""))
    published=bool(month_info)
    if report_id==PNI_FACILITY_REPORT_ID:
        raw_filters=payload.get("reportFilters") if isinstance(payload.get("reportFilters"),dict) else {}
        raw_management=raw_filters.get("cnesManagement") or raw_filters.get("cnesManagementCode") or []
        if isinstance(raw_management,(str,int,float)): raw_management=[raw_management]
        allowed_management={"MUNICIPAL","ESTADUAL","DUPLA","NAO_INFORMADA"}
        if not isinstance(raw_management,(list,tuple)) or len(raw_management)>4:
            raise ValueError("O filtro de gestão do CNES é inválido.")
        management_selected={str(value or "").strip().upper() for value in raw_management if str(value or "").strip()}
        if not management_selected.issubset(allowed_management):
            raise ValueError("O filtro de gestão contém uma categoria inválida.")
        return _pni_establishment_report(data,dictionaries,year,month,uf,municipality,municipality_name,stale,published,month_info,management_selected,progress)
    counts={item["key"]:0 for item in PNI_INDICATOR_VACCINES}
    resident_total=0; outside_total=0
    for vaccine,dose,age,_sex,_condition,outside,count in (data or {}).get("cobertura") or []:
        count=int(count); resident_total+=count
        if outside: outside_total+=count
        if age not in PNI_INDICATOR_AGES: continue
        for item in PNI_INDICATOR_VACCINES:
            if dose==item["dose"] and vaccine in item["codes"]: counts[item["key"]]+=count
    births=None; births_note=""; sinasc_updated=""; sinasc_incomplete=False
    try:
        if progress: progress(70,"Somando os nascidos vivos do SINASC por residência da mãe")
        sinasc=_sinasc_resident_births(year,progress)
        sinasc_updated=sinasc.get("updatedAt") or ""
        if month>=_pni_sinasc_incomplete_from(sinasc["groups"]):
            sinasc_incomplete=True; births=0
        else:
            births=sum(int(item["births"]) for item in sinasc["groups"] if item["municipalityCode"]==municipality and item["month"]==month)
    except Exception as exc:
        births_note=f"Os nascidos vivos do SINASC de {year} não puderam ser lidos ({exc}); as coberturas ficam sem cálculo."
    usable=published and bool(births)
    row={"code":str(month),"monthName":PQAVS_MONTHS[month-1],"period":f"{month:02d}/{year}","births":None if sinasc_incomplete else births}
    met=0
    for item in PNI_INDICATOR_VACCINES:
        key=item["key"]
        row[key]=counts[key] if published else None
        coverage=round(100*counts[key]/births,1) if usable else None
        row[f"{key}Coverage"]=coverage
        if coverage is not None and coverage>=PNI_COVERAGE_GOAL: met+=1
    row["goalsMet"]=met if usable else None
    row["residentDoses"]=resident_total if published else None
    row["outsideShare"]=_pqavs_percent(outside_total,resident_total) if published else None
    primary={"id":"month","label":"MÊS DA VACINAÇÃO","kind":"primary","primaryField":"monthName","secondaryField":"period","filterFields":["monthName","period"],"sortField":"code","type":"text","sticky":True}
    columns=[primary,{"id":"births","label":"NASCIDOS VIVOS · RESIDÊNCIA DA MÃE","field":"births","type":"number","decimals":0}]
    for item in PNI_INDICATOR_VACCINES:
        columns.append({"id":item["key"],"label":f"DOSES · {item['short']}","field":item["key"],"type":"number","decimals":0})
        columns.append({"id":f"{item['key']}Coverage","label":f"COBERTURA · {item['short']} (%)","field":f"{item['key']}Coverage","type":"number","decimals":1})
    columns+=[
        {"id":"goalsMet","label":f"VACINAS ≥ {PNI_COVERAGE_GOAL}% NO MÊS","field":"goalsMet","type":"number","decimals":0},
        {"id":"residentDoses","label":"TODAS AS DOSES DE MORADORES","field":"residentDoses","type":"number","decimals":0},
        {"id":"outsideShare","label":"% APLICADAS EM OUTRO MUNICÍPIO","field":"outsideShare","type":"number","decimals":1},
        {"id":"detail","label":"DETALHAR","kind":"action","actionLabel":"Vacinas →"},
    ]
    def pct(value): return {"value":value,"decimals":1,"suffix":"%"} if value is not None else {"text":"—"}
    kpis=[{"label":f"RESULTADO DO INDICADOR · VACINAS COM COBERTURA ≥ {PNI_COVERAGE_GOAL}%","value":{"value":met*25,"decimals":0,"suffix":"%"} if usable else {"text":"—"},"kind":"goalShare","fields":[item["key"] for item in PNI_INDICATOR_VACCINES],"denominatorField":"births","threshold":PNI_COVERAGE_GOAL}]
    kpis+=[{"label":f"COBERTURA · {item['label'].upper()}","value":pct(row[f"{item['key']}Coverage"]),"kind":"rate","numeratorField":item["key"],"denominatorField":"births","scale":100,"suffix":"%"} for item in PNI_INDICATOR_VACCINES]
    source=(month_info or {}).get("fonte") or {}
    notes+=[
        "Cobertura = doses da última dose do esquema aplicadas em crianças de até 1 ano (idade 0 ou 1 ano na data da vacinação) que moram no município ÷ nascidos vivos do SINASC de mães residentes, no mesmo mês × 100. Fórmula da ficha do indicador 4 do PQA-VS (Portaria GM/MS nº 6.878/2025).",
        f"Resultado do indicador: cada vacina com cobertura de {PNI_COVERAGE_GOAL}% ou mais vale 25%; as quatro juntas, 100%. A avaliação é anual: selecione os 12 meses para o resultado do ano. Os indicadores do topo são recalculados sobre o período inteiro.",
        "Vacinas contadas: Pentavalente 3ª dose (inclui a pentavalente acelular e a hexavalente acelular); Poliomielite 3ª dose (VIP e hexavalente acelular); Pneumocócica 10-valente 2ª dose; Tríplice viral 1ª dose. A ficha não lista as vacinas combinadas; confira com a nota técnica de coberturas do Ministério da Saúde.",
        "Registros excluídos na RNDS não são contados. A idade vem em anos inteiros na base pública; por isso não é possível conferir se a dose foi aplicada na idade recomendada.",
        f"Fonte: doses aplicadas do PNI (RNDS), arquivos mensais do Ministério da Saúde lidos inteiros e resumidos por município pelo TabulaSUS (release pni-dados-{year}, atualizada semanalmente); SINASC, CSV anual"+(f" atualizado em {sinasc_updated}" if sinasc_updated else "")+". A data de cada arquivo aparece no detalhe do mês.",
    ]
    if month_info and view=="detail":
        notes.append(f"Arquivo de {PQAVS_MONTHS[month-1].lower()} de {year}: publicado pelo Ministério em {source.get('last_modified') or 'data não informada'}; resumido pelo TabulaSUS em {str(month_info.get('processado_em'))[:10]} ({month_info.get('conferencia') or 'sem conferência'}).")
    if not published: notes.insert(0,f"O Ministério da Saúde ainda não publicou o arquivo de doses aplicadas de {PQAVS_MONTHS[month-1].lower()} de {year}, ou ele ainda não foi processado. As doses e coberturas deste mês não representam zero.")
    elif data is None: notes.insert(0,f"Não há doses registradas para moradores de {municipality_name} em {PQAVS_MONTHS[month-1].lower()} de {year}.")
    if year==date.today().year: notes.append("Os dados do ano corrente são preliminares, tanto no PNI quanto no SINASC: os meses mais recentes ainda recebem registros, e a cobertura tende a subir com as atualizações.")
    if births_note: notes.append(births_note)
    if published and sinasc_incomplete:
        notes.insert(0,f"O SINASC de {year} ainda não tem todos os nascidos vivos de {PQAVS_MONTHS[month-1].lower()} (a base preliminar chega com alguns meses de atraso). As doses aparecem, mas a cobertura do mês fica sem cálculo e o mês não entra nos indicadores do topo.")
    elif published and births==0 and not births_note:
        notes.insert(0,f"O SINASC de {year} não tem nascidos vivos de mães residentes em {PQAVS_MONTHS[month-1].lower()}; a cobertura do mês fica sem cálculo.")
    if stale: notes.append("Não foi possível consultar a release de dados agora; o resultado usa a última lista de meses salva neste computador.")
    totals={item["key"]:(counts[item["key"]] if usable else 0) for item in PNI_INDICATOR_VACCINES}
    result={"ok":True,"report":PNI_REPORT_ID,"view":"summary","flatTable":True,"file":"PNI · SINASC","year":year,"month":month,"uf":uf,"state":PREDEFINED_UF_NAMES[uf],
        "municipality":municipality_name,"municipalityCode":municipality,"filters":[],"numerator":met if usable else 0,"denominator":len(PNI_INDICATOR_VACCINES) if usable else 0,
        "births":births if usable else 0,**totals,"rows":[row],"records":resident_total,"columns":columns,
        "metrics":[{"id":"births","label":"Nascidos vivos","decimals":0},*({"id":item["key"],"label":item["label"],"decimals":0} for item in PNI_INDICATOR_VACCINES)],
        "kpis":kpis,"notes":notes,"emptyStateMessage":"","cachedAt":time.time()}
    if view=="detail":
        detail=_pni_detail(data,dictionaries,year,month)
        result.update({key:value for key,value in detail.items() if key!="detailNote"})
        result["notes"]=[detail["detailNote"],*result["notes"]]
        result.update({"view":"detail","establishmentCode":str(month),"establishmentName":f"{month:02d}/{year}"})
    return result

def predefined_pqavs(payload: dict[str,Any], progress=None):
    if progress is None: return _predefined_pqavs_impl(payload,None)
    stop=threading.Event(); progress_lock=threading.Lock()
    latest={"percent":5,"stage":"Preparando as bases do SINAN"}
    def publish(percent,stage):
        with progress_lock:
            latest["percent"]=percent; latest["stage"]=stage
            progress(percent,stage)
    def heartbeat():
        while not stop.wait(4):
            try:
                with progress_lock: progress(latest["percent"],latest["stage"])
            except Exception: pass
    thread=threading.Thread(target=heartbeat,name="pqavs-progress-heartbeat",daemon=True)
    thread.start()
    try: return _predefined_pqavs_impl(payload,publish)
    finally:
        stop.set(); thread.join(timeout=1)

def _pqavs_percent(numerator: int, denominator: int):
    return round(100*numerator/denominator,1) if denominator else None

def _pqavs_selected_management(filters: dict[str,Any]) -> set[str]:
    raw=filters.get("cnesManagementCode") or []
    if isinstance(raw,str): raw=[raw]
    allowed={"MUNICIPAL","ESTADUAL","DUPLA","NAO_INFORMADA"}
    if not isinstance(raw,(list,tuple)) or len(raw)>4:
        raise ValueError("O filtro de gestão do CNES é inválido.")
    selected={str(value or "").strip().upper() for value in raw if str(value or "").strip()}
    if not selected.issubset(allowed):
        raise ValueError("O filtro de gestão contém uma categoria inválida.")
    return selected

def _predefined_pqavs_impl(payload: dict[str,Any], progress=None):
    report_id=str(payload.get("predefinedReport") or "")
    if report_id==CHAGAS_REPORT_ID: return _predefined_chagas_impl(payload,progress)
    if report_id==MATERNAL_REPORT_ID: return _predefined_maternal_impl(payload,progress)
    if report_id in {PNI_REPORT_ID,PNI_FACILITY_REPORT_ID}: return _predefined_pni_impl(payload,progress,report_id)
    spec=PQAVS_REPORTS.get(report_id)
    if spec is None: raise ValueError("Indicador PQA-VS não reconhecido.")
    year=payload.get("year"); month=payload.get("month"); municipality=str(payload.get("municipalityCode") or "")
    uf=str(payload.get("uf") or "").upper()
    if not isinstance(year,int) or not PQAVS_FIRST_YEAR<=year<=date.today().year or not isinstance(month,int) or not 1<=month<=12:
        raise ValueError(f"Selecione um mês de {PQAVS_FIRST_YEAR} em diante.")
    if uf not in PREDEFINED_UF_CODES or not re.fullmatch(r"\d{6}",municipality) or municipality[:2]!=PREDEFINED_UF_CODES[uf]:
        raise ValueError("Selecione um município válido.")
    view=str(payload.get("view") or "summary")
    if view not in {"summary","detail"} or (view=="detail" and report_id not in PQAVS_DETAIL_REPORTS): raise ValueError("Este indicador tem apenas a visão mensal.")
    case_items=[]
    municipality_name=_report_label(payload.get("municipalityName") or "")[:100] or f"Município {municipality}"
    filters=payload.get("reportFilters") if isinstance(payload.get("reportFilters"),dict) else {}
    month_name=PQAVS_MONTHS[month-1]
    row={"code":str(month),"monthName":month_name,"period":f"{month:02d}/{year}"}
    primary={"id":"month","label":"MÊS","kind":"primary","primaryField":"monthName","secondaryField":"period","filterFields":["monthName","period"],"sortField":"code","type":"text","sticky":True}
    notes=[]; extra_kpi=None; filter_summary=[]
    def metric(key,label): return {"id":key,"label":label,"metricId":key,"type":"number","decimals":0}
    percent_column={"id":"percent","label":"% DO INDICADOR","field":"percent","type":"percent","decimals":1}
    if report_id=="pqavs-obitos-arboviroses":
        basis_values=[str(item) for item in (filters.get("basis") or []) if str(item) in {"notification","residence"}]
        basis="r" if basis_values[:1]==["residence"] else "n"
        filter_summary.append({"label":"Município considerado","value":"residência" if basis=="r" else "notificação"})
        management_selected=_pqavs_selected_management(filters)
        if management_selected:
            filter_summary.append({"label":"Gestão da unidade notificadora","value":", ".join({"MUNICIPAL":"Municipal","ESTADUAL":"Estadual","DUPLA":"Dupla","NAO_INFORMADA":"Não informada"}[value] for value in sorted(management_selected))})
        if progress: progress(5,"Preparando dengue e chikungunya do SINAN")
        dengue=_pqavs_source("DENG",year,uf,progress); chik=_pqavs_source("CHIK",year,uf,progress)
        today=date.today()
        values={}
        for prefix,source in (("dengue",dengue),("chik",chik)):
            bucket=_pqavs_bucket(source,municipality,f"{basis}|{month}")
            case_items.extend(bucket.get("items") or [])
            open_dates=[_pqavs_date(item) for item in bucket.get("open") or []]
            open_window=sum(1 for item in open_dates if item and (today-item).days<=60)
            values[prefix]={"deaths":int(bucket.get("deaths") or 0),"onTime":int(bucket.get("onTime") or 0),"openWindow":open_window,"openLate":len(open_dates)-open_window}
        if management_selected:
            unit_codes=sorted({str(item.get("unit") or "") for item in case_items if re.fullmatch(r"\d{7}",str(item.get("unit") or ""))})
            unit_metadata,_,lookup_failures=_sinan_cnes_unit_metadata(unit_codes,year,month,progress)
            if lookup_failures:
                raise RuntimeError("Não foi possível confirmar a gestão de todas as unidades no CNES. Tente novamente quando o cadastro estiver disponível.")
            case_items=[item for item in case_items if item.get("unit") and unit_metadata.get(item["unit"],{}).get("management") in management_selected]
            values={"dengue":{"deaths":0,"onTime":0,"openWindow":0,"openLate":0},"chik":{"deaths":0,"onTime":0,"openWindow":0,"openLate":0}}
            valid_classes={"dengue":{"10","11","12","5"},"chik":{"13","5"}}
            for item in case_items:
                category="dengue" if item.get("disease")=="DENG" else "chik"
                notified=_pqavs_date(item.get("notified")); closed=_pqavs_date(item.get("closed"))
                values[category]["deaths"]+=1
                if closed:
                    if notified and item.get("classification") in valid_classes[category] and 0<=(closed-notified).days<=60:
                        values[category]["onTime"]+=1
                elif notified and (today-notified).days<=60:
                    values[category]["openWindow"]+=1
                else:
                    values[category]["openLate"]+=1
        numerator=values["dengue"]["onTime"]+values["chik"]["onTime"]
        denominator=sum(item["deaths"]-item["openWindow"] for item in values.values())
        row.update({"dengueDeaths":values["dengue"]["deaths"],"dengueOnTime":values["dengue"]["onTime"],"chikDeaths":values["chik"]["deaths"],"chikOnTime":values["chik"]["onTime"],"openWindow":values["dengue"]["openWindow"]+values["chik"]["openWindow"],"openLate":values["dengue"]["openLate"]+values["chik"]["openLate"],"numerator":numerator,"denominator":denominator})
        primary["label"]="MÊS DA NOTIFICAÇÃO"
        metric_items=[("dengueDeaths","ÓBITOS SUSPEITOS · DENGUE"),("dengueOnTime","ENCERRADOS ≤ 60 DIAS · DENGUE"),("chikDeaths","ÓBITOS SUSPEITOS · CHIKUNGUNYA"),("chikOnTime","ENCERRADOS ≤ 60 DIAS · CHIKUNGUNYA"),("openWindow","EM ABERTO AINDA NO PRAZO"),("openLate","EM ABERTO HÁ MAIS DE 60 DIAS"),("numerator","NUMERADOR"),("denominator","DENOMINADOR")]
        sources=[dengue,chik]
        labels=("ÓBITOS ENCERRADOS ≤ 60 DIAS","ÓBITOS NO DENOMINADOR")
        extra_kpi={"label":"EM ABERTO HÁ MAIS DE 60 DIAS","value":{"value":row["openLate"]},"kind":"sum"}
        notes+=[
            "Numerador: óbitos (evolução 2, 3 ou 4) com classificação final dengue (10, 11, 12) ou descartado (5) — chikungunya (13) ou descartado (5) — encerrados em até 60 dias da notificação.",
            f"Denominador: todos os óbitos suspeitos notificados, de qualquer classificação, menos os ainda não encerrados que estão dentro dos 60 dias em {today.strftime('%d/%m/%Y')} (data desta análise).",
            "Período: semana epidemiológica da notificação no ano selecionado; o mês usa a data de notificação. Para o resultado anual, selecione os 12 meses.",
            f"Município considerado: {'residência' if basis=='r' else 'notificação'} (troque em Alterar recorte). A ficha não define o município de agregação. Municípios sem óbitos suspeitos não pontuam no PQA-VS.",
        ]
        if management_selected:
            notes.append("O filtro por gestão associa o CNES da unidade notificadora à classificação CNES da competência, com cadastro atual como alternativa quando o histórico não existe. Registros sem CNES válido ou sem classificação confirmável ficam fora deste recorte; o resultado filtrado não substitui a apuração municipal oficial do PQA-VS.")
    elif report_id=="pqavs-sifilis-congenita":
        if progress: progress(5,"Preparando sífilis congênita e em gestantes do SINAN")
        sources=[]; congenital=0; pregnant=0
        for file_year in (year,year+1):
            for prefix in ("SIFC","SIFG"):
                source=_pqavs_source(prefix,file_year,uf,progress); sources.append(source)
                bucket=_pqavs_bucket(source,municipality,f"{year}|{month}")
                congenital+=int(bucket.get("congenital") or 0); pregnant+=int(bucket.get("pregnant") or 0)
        numerator,denominator=congenital,pregnant
        row.update({"congenital":congenital,"pregnant":pregnant,"numerator":numerator,"denominator":denominator})
        primary["label"]="MÊS DO DIAGNÓSTICO"
        metric_items=[("congenital","A · SÍFILIS CONGÊNITA < 1 ANO"),("pregnant","B · SÍFILIS EM GESTANTES")]
        labels=("A · SÍFILIS CONGÊNITA < 1 ANO","B · SÍFILIS EM GESTANTES")
        notes+=[
            "Indicador = A ÷ B × 100, pelo município de residência e ano de diagnóstico. A: casos de sífilis congênita recente, aborto e natimorto por sífilis (exclui tardia e descartados), como no painel do DATHI. B: casos de sífilis em gestantes.",
            f"São somadas as bases de notificação de {year} e {year+1}, porque casos diagnosticados no fim do ano podem ser notificados no ano seguinte. Notificações feitas depois disso não entram.",
            "No PQA-VS o Ministério usa o dado consolidado pelo DATHI no penúltimo ano completo (painel indicadoressifilis.aids.gov.br); este cálculo com a base do SINAN serve para acompanhamento e pode diferir do painel.",
        ]
    elif report_id=="pqavs-violencia-raca-cor":
        if progress: progress(5,"Preparando as notificações de violência do SINAN")
        source=_pqavs_source("VIOL",year,uf,progress); sources=[source]
        bucket=_pqavs_bucket(source,municipality,str(month))
        total=int(bucket.get("total") or 0); valid=int(bucket.get("valid") or 0)
        numerator,denominator=valid,total
        row.update({"total":total,"valid":valid,"ignored":int(bucket.get("ignored") or 0),"blank":int(bucket.get("blank") or 0),"numerator":numerator,"denominator":denominator})
        primary["label"]="MÊS DA NOTIFICAÇÃO"
        metric_items=[("total","NOTIFICAÇÕES DE VIOLÊNCIA"),("valid","RAÇA/COR VÁLIDA"),("ignored","RAÇA/COR IGNORADA"),("blank","RAÇA/COR EM BRANCO")]
        labels=("RAÇA/COR VÁLIDA","NOTIFICAÇÕES")
        extra_kpi={"label":"IGNORADA OU EM BRANCO","value":{"value":row["ignored"]+row["blank"]},"kind":"sum"}
        notes+=[
            "Numerador: notificações de violência interpessoal e autoprovocada com raça/cor Branca, Preta, Amarela, Parda ou Indígena. Denominador: todas as notificações. Ignorado ou em branco é informação não válida.",
            "Recorte pelo município de notificação e ano da notificação; o mês usa a data de notificação. Municípios sem notificação de violência não pontuam no PQA-VS.",
        ]
    elif report_id=="pqavs-contatos-hanseniase":
        if progress: progress(5,"Preparando as coortes de hanseníase do SINAN")
        management_selected=_pqavs_selected_management(filters)
        if management_selected:
            filter_summary.append({"label":"Gestão da unidade notificadora","value":", ".join({"MUNICIPAL":"Municipal","ESTADUAL":"Estadual","DUPLA":"Dupla","NAO_INFORMADA":"Não informada"}[value] for value in sorted(management_selected))})
        pb_year,mb_year=year-1,year-2
        sources=[]; totals={"pb":{"cases":0,"registered":0,"examined":0},"mb":{"cases":0,"registered":0,"examined":0}}
        all_cases=0; all_cases_by_unit=defaultdict(int)
        for file_year in (year,year+1):
            source=_pqavs_source("HANS",file_year,uf,progress)
            if source not in sources: sources.append(source)
            all_cases+=int(_pqavs_bucket(source,municipality,f"{year}|{month}|all").get("notifications") or 0)
            if management_selected:
                key_prefix=f"{year}|{month}|all|"
                for bucket_key,bucket in (((source.get("municipalities") or {}).get(municipality) or {}).items()):
                    if not bucket_key.startswith(key_prefix): continue
                    unit_code=bucket_key[len(key_prefix):]
                    if re.fullmatch(r"\d{7}",unit_code): all_cases_by_unit[unit_code]+=int(bucket.get("notifications") or 0)
        for group,diagnosis_year in (("pb",pb_year),("mb",mb_year)):
            for file_year in (diagnosis_year,diagnosis_year+1):
                source=_pqavs_source("HANS",file_year,uf,progress)
                if source not in sources: sources.append(source)
                bucket=_pqavs_bucket(source,municipality,f"{diagnosis_year}|{month}|{group}")
                case_items.extend({**item,"cohortYear":diagnosis_year} for item in bucket.get("items") or [])
                for key in totals[group]: totals[group][key]+=int(bucket.get(key) or 0)
        if management_selected:
            all_metadata,_,lookup_failures=_sinan_cnes_unit_metadata(sorted(all_cases_by_unit),year,month,progress)
            if lookup_failures:
                raise RuntimeError("Não foi possível confirmar a gestão de todas as unidades no CNES. Tente novamente quando o cadastro estiver disponível.")
            all_cases=sum(count for code,count in all_cases_by_unit.items() if all_metadata.get(code,{}).get("management") in management_selected)
            cohort_management={}
            for cohort_year in sorted({int(item.get("cohortYear") or 0) for item in case_items}):
                codes=sorted({str(item.get("unit") or "") for item in case_items if int(item.get("cohortYear") or 0)==cohort_year and re.fullmatch(r"\d{7}",str(item.get("unit") or ""))})
                metadata,_,lookup_failures=_sinan_cnes_unit_metadata(codes,cohort_year,month,progress)
                if lookup_failures:
                    raise RuntimeError("Não foi possível confirmar a gestão de todas as unidades das coortes no CNES. Tente novamente quando o cadastro estiver disponível.")
                cohort_management.update({(cohort_year,code):item.get("management") for code,item in metadata.items()})
            case_items=[item for item in case_items if item.get("unit") and cohort_management.get((int(item.get("cohortYear") or 0),item.get("unit"))) in management_selected]
            totals={"pb":{"cases":0,"registered":0,"examined":0},"mb":{"cases":0,"registered":0,"examined":0}}
            for item in case_items:
                group=item.get("group")
                if group not in totals: continue
                totals[group]["cases"]+=1
                totals[group]["registered"]+=int(item.get("registered") or 0)
                totals[group]["examined"]+=int(item.get("examined") or 0)
        numerator=totals["pb"]["examined"]+totals["mb"]["examined"]
        denominator=totals["pb"]["registered"]+totals["mb"]["registered"]
        row.update({"allCases":all_cases,"pbCases":totals["pb"]["cases"],"pbRegistered":totals["pb"]["registered"],"pbExamined":totals["pb"]["examined"],"mbCases":totals["mb"]["cases"],"mbRegistered":totals["mb"]["registered"],"mbExamined":totals["mb"]["examined"],"numerator":numerator,"denominator":denominator,"period":f"PB {month:02d}/{pb_year} · MB {month:02d}/{mb_year}"})
        primary["label"]="MÊS DO DIAGNÓSTICO"
        metric_items=[("allCases",f"NOTIFICAÇÕES DE HANSENÍASE · {year}"),("pbCases",f"CASOS NOVOS PB · {pb_year}"),("pbRegistered","CONTATOS REGISTRADOS PB"),("pbExamined","CONTATOS EXAMINADOS PB"),("mbCases",f"CASOS NOVOS MB · {mb_year}"),("mbRegistered","CONTATOS REGISTRADOS MB"),("mbExamined","CONTATOS EXAMINADOS MB")]
        labels=("CONTATOS EXAMINADOS PB+MB","CONTATOS REGISTRADOS PB+MB")
        extra_kpi={"label":f"NOTIFICAÇÕES DE HANSENÍASE · {year}","value":{"value":all_cases},"kind":"sum"}
        notes+=[
            f"Coortes da avaliação {year}: casos novos paucibacilares diagnosticados em {pb_year} (classificação atual PB e esquema PQT/PB/6 doses) e multibacilares diagnosticados em {mb_year} (MB e PQT/MB/12 doses).",
            "Modo de entrada: caso novo. Saem da conta erro diagnóstico e transferências para outro município, estado ou país (avaliação municipal). Município de residência atual; contatos registrados e examinados conforme o último acompanhamento enviado à base nacional.",
            "A coluna de notificações conta os registros da ficha no SINAN no mês de diagnóstico; não representa pessoas únicas. O indicador de contatos mantém, em separado, as coortes e regras oficiais.",
            "Para o resultado da avaliação, selecione os 12 meses. Municípios com casos novos e sem contatos registrados não cumprem a meta; sem casos novos nas coortes, não pontuam.",
        ]
        if management_selected:
            notes.append("O filtro por gestão associa o CNES da unidade notificadora à classificação CNES do mês de diagnóstico; quando o histórico cadastral não existe, usa o cadastro atual. Registros sem CNES válido ou classificação confirmável ficam fora deste recorte, que é uma análise gerencial e não substitui a apuração municipal oficial do PQA-VS.")
    elif report_id=="pqavs-contatos-tuberculose":
        basis_values=[str(item) for item in (filters.get("basis") or []) if str(item) in {"residence","current","notification"}]
        basis=basis_values[0] if basis_values else "residence"
        basis_key={"residence":"r","current":"u","notification":"n"}[basis]
        basis_label={"residence":"residência na notificação","current":"município atual do acompanhamento","notification":"município de notificação"}[basis]
        filter_summary.append({"label":"Município considerado","value":basis_label})
        if progress: progress(5,"Preparando os casos de tuberculose do SINAN")
        sources=[]; totals={"cases":0,"identified":0,"examined":0,"pulmonaryCases":0,"notifications":0}
        for file_year in (year,year+1):
            source=_pqavs_source("TUBE",file_year,uf,progress); sources.append(source)
            bucket=_pqavs_bucket(source,municipality,f"{basis_key}|{year}|{month}")
            case_items.extend(bucket.get("items") or [])
            for key in totals: totals[key]+=int(bucket.get(key) or 0)
        numerator,denominator=totals["examined"],totals["identified"]
        row.update({**totals,"numerator":numerator,"denominator":denominator})
        primary["label"]="MÊS DO DIAGNÓSTICO"
        metric_items=[("notifications",f"NOTIFICAÇÕES DE TUBERCULOSE · {year}"),("pulmonaryCases","CASOS NOVOS PULMONARES ELEGÍVEIS"),("cases","COM CONFIRMAÇÃO LABORATORIAL"),("identified","CONTATOS IDENTIFICADOS"),("examined","CONTATOS EXAMINADOS")]
        labels=("CONTATOS EXAMINADOS","CONTATOS IDENTIFICADOS")
        extra_kpi={"label":f"NOTIFICAÇÕES DE TUBERCULOSE · {year}","value":{"value":totals["notifications"]},"kind":"sum"}
        notes+=[
            "Casos novos (tipo de entrada caso novo, não sabe ou pós-óbito), forma pulmonar ou pulmonar + extrapulmonar, exceto mudança de diagnóstico, com confirmação laboratorial: baciloscopia, cultura ou teste rápido molecular positivo.",
            f"Município considerado: {basis_label} (troque em Alterar recorte). A ficha manda usar a linha \"Mun Res BR2\" do TabWin sem dizer o campo; o padrão é a residência informada na notificação (ID_MN_RESI). Ano de diagnóstico; são somadas as bases de notificação de {year} e {year+1}. Os contatos são os registrados no último acompanhamento enviado à base nacional.",
            "A coluna de notificações conta os registros da ficha no SINAN no mês de diagnóstico; não representa pessoas únicas. O indicador de contatos mantém, em separado, apenas os casos que atendem às regras do PQA-VS.",
        ]
    else:
        raise ValueError("Indicador PQA-VS não implementado.")
    if sources and all(item.get("missing") or item.get("future") for item in sources):
        raise ValueError("O DATASUS ainda não publicou os arquivos necessários para este período. Isso não significa que houve zero casos.")
    percent=_pqavs_percent(numerator,denominator)
    row["percent"]=percent
    if report_id in {"pqavs-contatos-hanseniase","pqavs-contatos-tuberculose"} and numerator>denominator:
        notes.append("Há mais contatos examinados que registrados em algum mês: isso vem da própria base do SINAN (contatos registrados não atualizados no acompanhamento) e o cálculo oficial também não limita o resultado a 100%.")
    columns=[primary,*(metric(key,label) for key,label in metric_items),percent_column]
    if report_id in PQAVS_DETAIL_REPORTS: columns.append({"id":"detail","label":"DETALHAR","kind":"action","actionLabel":"Casos →"})
    goal=spec["goal"]
    kpis=[{"label":labels[0],"value":{"value":numerator},"kind":"sum"},{"label":labels[1],"value":{"value":denominator},"kind":"sum"},{"label":f"RESULTADO · META {goal.upper()}" if spec["goalValue"] is not None else "RESULTADO","value":{"value":percent,"decimals":1,"suffix":"%"} if percent is not None else {"text":"—"},"kind":"percent"}]
    if extra_kpi: kpis.append(extra_kpi)
    stage_note=f"Fonte: SINAN, bases públicas nacionais do DATASUS — {_pqavs_source_label(sources)}. Bases preliminares mudam a cada atualização."
    notes=[f"PQA-VS 2025 · indicador {spec['number']} ({spec['label']}). Meta: {goal}. Regras da Portaria GM/MS nº 6.878/2025, Anexo II.",*notes,stage_note]
    if any(item.get("missing") for item in sources):
        notes.append("Há arquivos de alguns anos que ainda não foram publicados pelo DATASUS. Os casos exibidos abrangem apenas os arquivos disponíveis; a ausência de arquivo não foi contada como zero casos.")
    if any(item.get("stale") for item in sources): notes.append("Não foi possível atualizar alguma base agora; o resultado usa a última leitura salva neste computador.")
    result={"ok":True,"report":report_id,"view":"summary","flatTable":True,"file":"SINAN · bases públicas","year":year,"month":month,"uf":uf,"state":PREDEFINED_UF_NAMES[uf],"municipality":municipality_name,"municipalityCode":municipality,"filters":filter_summary,"numerator":numerator,"denominator":denominator,"rows":[row],"records":denominator,"columns":columns,"metrics":[{"id":key,"label":label.title(),"decimals":0} for key,label in metric_items],"kpis":kpis,"notes":notes,"emptyStateMessage":"","cachedAt":time.time()}
    if view=="detail":
        detail=_pqavs_detail(report_id,case_items,year,month,date.today())
        result.update({key:value for key,value in detail.items() if key!="detailNote"})
        result["notes"]=[detail["detailNote"],*result["notes"]]
        result.update({"view":"detail","establishmentCode":str(month),"establishmentName":f"{month:02d}/{year}"})
    return result

def _sinan_cnes_unit_metadata(codes: list[str], year: int, month: int, progress=None):
    """Resolve current unit identity and competence-aware management/legal-nature classifications."""
    valid=sorted({re.sub(r"\D","",str(code or "")) for code in codes if re.fullmatch(r"\d{7}",re.sub(r"\D","",str(code or "")))})
    if not valid: return {},0,0
    competence=f"{year:04d}{month:02d}"
    # Reuse the app's competence-aware CNES lookup for management and legal nature.
    # The direct current record below is only a fallback for those classifications.
    history_progress=(lambda percent,stage: progress(min(91,89+int(max(0,percent-80)*0.2)),stage)) if progress else None
    historical,_,_=_cnes_establishment_classifications(valid,year,month,need_sus=False,progress=history_progress)
    target=cache_target("sinan_cnes_units",{"version":3})
    metadata={}; missing=[]; failed=0; now=time.time(); ttl=30*86400
    with interprocess_lock(target.with_suffix(".lock")):
        cached=cache_read(target)
        entries=cached.get("units",{}) if isinstance(cached,dict) and isinstance(cached.get("units"),dict) else {}
        for code in valid:
            entry=entries.get(code)
            try: fresh=isinstance(entry,dict) and now-float(entry.get("checkedAt",0))<ttl
            except (TypeError,ValueError,OverflowError): fresh=False
            if fresh:
                metadata[code]={key:entry.get(key) for key in ("name","municipalityCode","currentManagement","currentNatureGroup","currentNatureCode","neighborhood")}
            else: missing.append(code)
        if missing:
            if progress: progress(92,f"Consultando dados cadastrais das unidades no CNES · {len(missing)} unidade(s)")
            def lookup(code):
                data,ok=_cnes_open_data_json(f"/cnes/estabelecimentos/{code}")
                if not ok: return code,None,False
                if not isinstance(data,dict): return code,"",True
                returned=re.sub(r"\D","",str(data.get("codigo_cnes") or data.get("co_cnes") or "")).zfill(7)
                if returned!=code: return code,{},True
                name=next((_report_label(data.get(key) or "")[:180] for key in ("nome_fantasia","nome_razao_social") if _report_label(data.get(key) or "")),"")
                municipality=re.sub(r"\D","",str(data.get("codigo_municipio") or ""))
                nature_code=_cnes_nature_code(data.get("descricao_natureza_juridica_estabelecimento"))
                management=_normalize_cnes_management(data.get("tipo_gestao") or data.get("descricao_esfera_administrativa"))
                nature_group=_normalize_cnes_nature_group("",nature_code)
                neighborhood=_report_label(data.get("bairro_estabelecimento") or "")[:120]
                return code,{"name":name,"municipalityCode":municipality if re.fullmatch(r"\d{6}",municipality) else "","currentManagement":management,"currentNatureGroup":nature_group,"currentNatureCode":nature_code,"neighborhood":neighborhood},True
            with ThreadPoolExecutor(max_workers=min(8,len(missing)),thread_name_prefix="sinan-cnes") as executor:
                futures=[executor.submit(lookup,code) for code in missing]
                for future in as_completed(futures):
                    try: code,record,ok=future.result()
                    except Exception: failed+=1; continue
                    if not ok: failed+=1; continue
                    entries[code]={**(record if isinstance(record,dict) else {}),"checkedAt":now}
                    metadata[code]=record if isinstance(record,dict) else {}
            cache_write(target,{"fetched_at":now,"units":entries},max_bytes=2_000_000,keep=2)
    for code in valid:
        record=metadata.setdefault(code,{})
        historical_record=historical.get(code) if isinstance(historical,dict) else None
        if isinstance(historical_record,dict) and historical_record.get("source")=="competence":
            record.update({"management":historical_record.get("management") or "NAO_INFORMADA","natureGroup":historical_record.get("natureGroup") or "NAO_INFORMADA","natureCode":historical_record.get("legalNature") or "","classificationSource":"competence"})
        else:
            record.update({"management":record.get("currentManagement") or "NAO_INFORMADA","natureGroup":record.get("currentNatureGroup") or "NAO_INFORMADA","natureCode":record.get("currentNatureCode") or "","classificationSource":"current" if record.get("currentManagement") or record.get("currentNatureGroup") else "unavailable"})
    unresolved=sum(1 for code in valid if not metadata.get(code,{}).get("municipalityCode"))
    return metadata,unresolved,failed

def predefined_sinan_dengue(payload: dict[str,Any], progress=None):
    if progress is None: return _predefined_sinan_dengue_impl(payload,None)
    stop=threading.Event(); progress_lock=threading.Lock()
    latest={"percent":5,"stage":"Preparando o arquivo oficial do SINAN"}
    def publish(percent,stage):
        with progress_lock:
            latest["percent"]=percent; latest["stage"]=stage
            progress(percent,stage)
    def heartbeat():
        while not stop.wait(4):
            try:
                with progress_lock: progress(latest["percent"],latest["stage"])
            except Exception: pass
    thread=threading.Thread(target=heartbeat,name="sinan-progress-heartbeat",daemon=True)
    thread.start()
    try: return _predefined_sinan_dengue_impl(payload,publish)
    finally:
        stop.set(); thread.join(timeout=1)

def _predefined_sinan_dengue_impl(payload: dict[str,Any], progress=None):
    """Show weekly SINAN notifications, then the units and residences behind a week."""
    report_id=str(payload.get("predefinedReport") or "sinan-dengue")
    if report_id not in SINAN_AGRAVOS: raise ValueError("Agravo SINAN não disponível neste relatório.")
    agravo=SINAN_AGRAVOS[report_id]["label"]
    year=payload.get("year")
    month=payload.get("month")
    uf=str(payload.get("uf") or "").upper()
    municipality=str(payload.get("municipalityCode") or "")
    municipality_name=_report_label(payload.get("municipalityName") or "")[:100]
    view=str(payload.get("view") or "summary")
    if view not in {"summary","detail","full"}: raise ValueError("Selecione um agrupamento válido para o relatório do SINAN.")
    if not isinstance(year,int) or year<2000 or year>date.today().year: raise ValueError("Selecione um ano entre 2000 e o ano atual.")
    if not isinstance(month,int) or month<1 or month>12: raise ValueError("Selecione uma competência válida.")
    if uf not in PREDEFINED_UF_CODES or not re.fullmatch(r"\d{6}",municipality) or municipality[:2]!=PREDEFINED_UF_CODES[uf]: raise ValueError("Selecione o município das unidades notificadoras.")
    place=municipality_name or f"Município {municipality}"
    week_index=payload.get("weekIndex") if view=="detail" else None
    if view=="detail" and (not isinstance(week_index,int) or not 1<=week_index<=53):
        raise ValueError("Selecione uma semana epidemiológica válida para detalhar.")
    if progress: progress(5,"Preparando o arquivo oficial do SINAN")
    source_rows,source_units,source_details,source_mode,updated_at,invalid_onset,has_unit_field=_sinan_dengue_source_rows(year,municipality,report_id,progress)
    if progress: progress(89,"Associando unidades e filtros cadastrais do CNES")
    municipality_names={}
    try: municipality_names=_sinan_ibge_municipalities()
    except Exception: municipality_names={}
    rows=[]
    unit_unresolved=0; unit_lookup_failures=0; out_of_bel_em_notifications=0; filtered_notifications=0
    valid_management={"MUNICIPAL","ESTADUAL","DUPLA","NAO_INFORMADA"}
    valid_nature={"PUBLICO","PRIVADO","SEM_FINS_LUCRATIVOS","PESSOA_FISICA","OUTROS","NAO_INFORMADA"}
    def selected_codes(key,allowed):
        raw=payload.get(key) or []
        if isinstance(raw,(str,int,float)): raw=[raw]
        if not isinstance(raw,(list,tuple)) or len(raw)>20: raise ValueError("Os filtros CNES selecionados são inválidos.")
        values={str(item or "").strip().upper() for item in raw if str(item or "").strip()}
        if not values.issubset(allowed): raise ValueError("Os filtros CNES selecionados contêm uma categoria desconhecida.")
        return values
    selected_management=selected_codes("cnesManagementCode",valid_management)
    selected_nature=selected_codes("cnesNatureGroupCode",valid_nature)
    management_labels={"MUNICIPAL":"Gestão municipal","ESTADUAL":"Gestão estadual","DUPLA":"Dupla gestão","NAO_INFORMADA":"Gestão não identificada"}
    nature_labels={"PUBLICO":"Natureza pública","PRIVADO":"Natureza privada","SEM_FINS_LUCRATIVOS":"Sem fins lucrativos","PESSOA_FISICA":"Pessoa física","OUTROS":"Outras naturezas","NAO_INFORMADA":"Natureza não identificada"}
    selected_units=[dict(item) for item in source_units if int(item.get("month",0))==month]
    selected_details=[dict(item) for item in source_details if int(item.get("month",0))==month and (view=="full" or int(item.get("week",0))==week_index)] if view in {"detail","full"} else []
    cnes_codes=[str(item.get("unitCode") or "") for item in selected_units]
    unit_metadata,unit_unresolved,unit_lookup_failures=_sinan_cnes_unit_metadata(cnes_codes,year,month,progress)
    historical_classification_units=set(); current_classification_units=set()
    eligible_units={}
    for unit in selected_units:
        code=str(unit.get("unitCode") or "")
        metadata=unit_metadata.get(code,{})
        if not code or metadata.get("municipalityCode")!=municipality:
            out_of_bel_em_notifications+=int(unit.get("notifications",0)); continue
        management=str(metadata.get("management") or "NAO_INFORMADA")
        nature=str(metadata.get("natureGroup") or "NAO_INFORMADA")
        if metadata.get("classificationSource")=="competence": historical_classification_units.add(code)
        elif metadata.get("classificationSource")=="current": current_classification_units.add(code)
        if selected_management and management not in selected_management:
            filtered_notifications+=int(unit.get("notifications",0)); continue
        if selected_nature and nature not in selected_nature:
            filtered_notifications+=int(unit.get("notifications",0)); continue
        eligible_units[code]={
            "unitName":metadata.get("name") or f"Unidade CNES {code}","unitCode":code,
            "managementName":management_labels.get(management,"Gestão não identificada"),
            "natureGroupName":nature_labels.get(nature,"Natureza não identificada"),
            "neighborhood":metadata.get("neighborhood") or "Não informado",
        }
    metric_keys=("notifications","probable","confirmed","severe","dengueDeaths","discarded","hospitalizations","pregnant","diseaseDeaths","pending")
    if view=="summary":
        weekly={}
        for unit in selected_units:
            if str(unit.get("unitCode") or "") not in eligible_units: continue
            week=int(unit["week"])
            row=weekly.setdefault(week,{"code":str(week),"week":week,"weekName":f"Semana epidemiológica {week:02d}",**{key:0 for key in metric_keys}})
            for key in metric_keys: row[key]+=int(unit.get(key,0))
        rows=sorted(weekly.values(),key=lambda item:item["week"])
    else:
        for item in selected_details:
            code=str(item.get("unitCode") or "")
            unit=eligible_units.get(code)
            if unit is None: continue
            residence=str(item.get("residenceCode") or "")
            residence_name="Residência ignorada ou exterior" if residence=="999999" else municipality_names.get(residence,"Município de residência não identificado") if residence else "Residência não informada"
            rows.append({**item,**unit,"weekName":f"Semana epidemiológica {int(item['week']):02d}","residenceName":residence_name})
        rows.sort(key=lambda item:(item["week"],-item["notifications"],item["unitName"].casefold(),item["residenceName"].casefold()))
    month_names=("","janeiro","fevereiro","março","abril","maio","junho","julho","agosto","setembro","outubro","novembro","dezembro")
    monthly_counts=defaultdict(int)
    for item in source_rows: monthly_counts[int(item.get("month",0))]+=int(item.get("notifications",0))
    available_month=max((value for value,count in monthly_counts.items() if 1<=value<=12 and count>0),default=0)
    empty_state_message=""
    if not rows and view=="summary" and out_of_bel_em_notifications:
        empty_state_message=(f"Não foi possível confirmar no cadastro atual do CNES que as unidades responsáveis por {out_of_bel_em_notifications:,} notificação(ões) estão localizadas em {place}. Esses registros foram mantidos fora da tabela para preservar o recorte municipal.".replace(",","."))
    elif not rows and view=="summary" and filtered_notifications:
        empty_state_message=f"Há notificações de unidades de {place} neste mês, mas nenhuma atende aos filtros CNES selecionados. Remova ou ajuste os filtros de gestão e natureza jurídica."
    elif not rows and view=="detail":
        empty_state_message=f"A semana epidemiológica {week_index:02d} não tem notificações das unidades de {place} compatíveis com o recorte selecionado."
    elif not rows:
        if available_month:
            empty_state_message=(f"O arquivo oficial do SINAN, atualizado em {updated_at or 'data não informada'}, ainda não traz notificações com início dos sintomas em {month_names[month]} de {year} para {municipality_name or municipality}. "
                f"O mês mais recente com registros neste arquivo é {month_names[available_month]} de {year} ({format(monthly_counts[available_month], ',').replace(',', '.')} notificações). A ausência de registros pode refletir atraso de notificação ou atualização e não confirma ausência de casos.")
        else:
            empty_state_message=(f"O arquivo oficial do SINAN, atualizado em {updated_at or 'data não informada'}, não traz notificações com início dos sintomas para {municipality_name or municipality} em {year}. "
                "A ausência de registros pode refletir atraso de notificação ou atualização e não confirma ausência de casos.")
    totals={key:sum(int(row.get(key,0)) for row in rows) for key in metric_keys}
    total_month_records=totals["notifications"]
    additional_metrics=(
        [("probable","PROVÁVEIS · NÃO DESCARTADAS"),("confirmed","DENGUE CONFIRMADA"),("severe","CASOS GRAVES"),("dengueDeaths","ÓBITOS POR DENGUE"),("discarded","DESCARTADAS")]
        if report_id=="sinan-dengue" else
        [("probable","PROVÁVEIS · NÃO DESCARTADAS"),("confirmed","CHIKUNGUNYA CONFIRMADA"),("hospitalizations","NOTIFICAÇÕES COM INTERNAÇÃO"),("diseaseDeaths","ÓBITOS POR CHIKUNGUNYA"),("discarded","DESCARTADAS"),("pending","SEM CONCLUSÃO")]
        if report_id=="sinan-chikungunya" else
        [("probable","PROVÁVEIS · NÃO DESCARTADAS"),("confirmed","ZIKA CONFIRMADA"),("pregnant","GESTANTES NOTIFICADAS"),("diseaseDeaths","ÓBITOS POR ZIKA"),("discarded","DESCARTADAS"),("pending","SEM CONCLUSÃO")]
    )
    disease_name="Chikungunya" if report_id=="sinan-chikungunya" else "Zika"
    summary_kpis=(
        [{"label":"DENGUE CONFIRMADA","value":{"value":totals["confirmed"]}},{"label":"CASOS GRAVES","value":{"value":totals["severe"]}},{"label":"ÓBITOS POR DENGUE","value":{"value":totals["dengueDeaths"]}}]
        if report_id=="sinan-dengue" else
        [{"label":f"{disease_name.upper()} CONFIRMADA","value":{"value":totals["confirmed"]}},{"label":"NOTIFICAÇÕES COM INTERNAÇÃO" if report_id=="sinan-chikungunya" else "GESTANTES NOTIFICADAS","value":{"value":totals["hospitalizations" if report_id=="sinan-chikungunya" else "pregnant"]}},{"label":f"ÓBITOS POR {disease_name.upper()}","value":{"value":totals["diseaseDeaths"]}}]
    )
    result={
        "ok":True,"report":report_id,"view":view,"flatTable":True,"file":"SINAN · CSV oficial",
        "year":year,"month":month,"uf":uf,"state":PREDEFINED_UF_NAMES[uf],"municipality":place,"municipalityCode":municipality,"updatedAt":updated_at,"establishmentCode":str(week_index) if week_index else None,"establishmentName":f"Semana epidemiológica {week_index:02d}" if week_index else None,"emptyStateMessage":empty_state_message,
        "columns":[
            {"id":"week" if view!="detail" else "unit","label":"SEMANA EPIDEMIOLÓGICA" if view!="detail" else "UNIDADE NOTIFICADORA","kind":"primary","primaryField":"weekName" if view!="detail" else "unitName","secondaryField":"unitCode" if view=="detail" else None,"secondaryPrefix":"CNES " if view=="detail" else "","filterFields":["weekName","week"] if view!="detail" else ["unitName","unitCode"],"sortField":"week" if view!="detail" else "unitName","type":"text","sticky":True},
            *([{"id":"unit","label":"UNIDADE NOTIFICADORA","kind":"primary","primaryField":"unitName","secondaryField":"unitCode","secondaryPrefix":"CNES ","filterFields":["unitName","unitCode"],"sortField":"unitName","type":"text"}] if view=="full" else []),
            *([{"id":"residence","label":"MUNICÍPIO DE RESIDÊNCIA","field":"residenceName","type":"text","filterFields":["residenceName","residenceCode"]}] if view in {"detail","full"} else []),
            {"id":"notifications","label":"NOTIFICAÇÕES","metricId":"notifications","type":"number","decimals":0},
            *({"id":key,"label":label,"metricId":key,"type":"number","decimals":0} for key,label in additional_metrics),
            *([{"id":"neighborhood","label":"BAIRRO DA UNIDADE","field":"neighborhood","type":"text"},{"id":"management","label":"TIPO DE GESTÃO · CNES","field":"managementName","type":"text"},{"id":"nature","label":"NATUREZA JURÍDICA · CNES","field":"natureGroupName","type":"text"}] if view in {"detail","full"} else []),
            *([{"id":"detail","label":"DETALHAR","kind":"action","actionLabel":"Detalhar →"}] if view=="summary" else []),
        ],
        "metrics":[
            {"id":"notifications","label":"Notificações","decimals":0},
            *({"id":key,"label":label.title(),"decimals":0} for key,label in additional_metrics),
        ],
        "kpis":[
            {"label":"NOTIFICAÇÕES","value":{"value":totals["notifications"]}},
            *summary_kpis,
        ],
        "records":total_month_records,"rows":rows,"notes":[
            f"Fonte: arquivo CSV anual oficial do SINAN · {source_mode}. Município notificante: {municipality_name or municipality} ({municipality}). Arquivo atualizado em {updated_at or 'data não informada'}.",
            "Mês definido pela data de início dos sintomas (DT_SIN_PRI); semana epidemiológica informada no campo SEM_PRI do SINAN. A tabela detalhada reúne semana, unidade notificadora e município de residência. Semanas que atravessam dois meses aparecem em cada recorte com apenas os dias daquele mês.",
            "Nome, município cadastral e bairro da unidade vêm do CNES atual. Gestão e natureza jurídica usam primeiro o CNES da competência; quando não há registro histórico, o cadastro atual complementa a informação.",
            *( [f"A gestão e a natureza jurídica foram confirmadas no CNES da competência {year:04d}{month:02d} para {len(historical_classification_units)} unidade(s).".replace(",",".")] if historical_classification_units else [] ),
            *( [f"Gestão e natureza jurídica vieram do cadastro atual do CNES para {len(current_classification_units)} unidade(s), sem classificação histórica disponível para {year:04d}{month:02d}.".replace(",",".")] if current_classification_units else [] ),
            *(["Prováveis · não descartadas segue a definição do Portal de Dados Abertos do SUS: notificações suspeitas, exceto as descartadas. Dengue confirmada exige classificação final de dengue (1–4, 10–12) e critério laboratorial ou clínico-epidemiológico. Casos graves usam as classificações 2, 3, 4, 11 e 12 com critério confirmado; óbitos exigem evolução ‘óbito pelo agravo’ (código 2)."] if report_id=="sinan-dengue" else [
                f"Para {agravo}, prováveis são notificações não descartadas; confirmadas exigem classificação final {'13' if report_id=='sinan-chikungunya' else '1'}, descartadas usam {'5' if report_id=='sinan-chikungunya' else '2'}, e sem conclusão reúne classificação vazia, 0, 8 ou 9. Óbitos pelo agravo exigem caso confirmado e evolução 2.",
                "Internação registrada (HOSPITALIZ = 1) conta notificações, inclusive as ainda não confirmadas; não representa internações causadas por chikungunya." if report_id=="sinan-chikungunya" else "Gestantes notificadas (CS_GESTANT = 1 a 4) contam notificações de gestantes, inclusive as não confirmadas; não representam gestantes com Zika confirmada."
            ]),
            "Os totais contam notificações publicadas, sem deduplicação de pessoas. O SINAN é atualizado e revisado; para incidência, use município de residência e a população oficial como denominador.",
            *([empty_state_message] if empty_state_message else []),
            *( [f"{invalid_onset:,} registro(s) consultado(s) não tinham data de início dos sintomas ou semana epidemiológica válida e ficaram fora da série.".replace(",",".")] if invalid_onset else [] ),
            *( ["Alguns códigos de município de residência não foram encontrados no cadastro do IBGE; nesses casos o código foi preservado e o nome ficou não identificado."] if view=="detail" and any(row["residenceCode"] and row["residenceName"].startswith("Município de residência não") for row in rows) else [] ),
            *( [f"{out_of_bel_em_notifications:,} notificação(ões) foram omitidas porque o CNES não confirmou o município {place} para a unidade ou o código não pôde ser associado.".replace(",",".")] if out_of_bel_em_notifications else [] ),
            *( [f"{filtered_notifications:,} notificação(ões) de unidades em {place} ficaram fora por não corresponderem aos filtros CNES selecionados.".replace(",",".")] if filtered_notifications else [] ),
            *( [f"O serviço do CNES não respondeu para algumas unidades; os registros sem município confirmado ficaram fora do recorte {place} e podem ser consultados novamente ao atualizar o relatório."] if unit_lookup_failures else [] ),
            *( ["O CSV anual não contém o campo ID_UNIDADE; não foi possível associar notificações a unidades do CNES."] if not has_unit_field else [] ),
        ],"cachedAt":time.time(),"filters":[{"label":"Município notificante","value":place}]+([{"label":"Gestão CNES","value":", ".join(management_labels[value] for value in sorted(selected_management))}] if selected_management else [])+([{"label":"Natureza jurídica CNES","value":", ".join(nature_labels[value] for value in sorted(selected_nature))}] if selected_nature else []),
    }
    if progress: progress(98,"Preparando a tabela e os indicadores do mês")
    return result

# ---------------------------------------------------------------------------
# APAC e RAAS do SIA: oncologia (AQ quimioterapia + AR radioterapia), terapia
# renal substitutiva (ATD) e atenção psicossocial/CAPS (PS). Arquivos mensais
# por UF, baixados pelo mesmo caminho do SIA/PA. O CNS do paciente vem
# cifrado pelo DATASUS; serve apenas para contar pacientes distintos.
# ---------------------------------------------------------------------------
SIA_APAC_REPORTS={
    "sia-apac-oncologia":{"kinds":("AQ","AR"),"title":"Oncologia"},
    "sia-apac-dialise":{"kinds":("ATD",),"title":"Terapia renal substitutiva"},
    "sia-raas-caps":{"kinds":("PS",),"title":"Atenção psicossocial · CAPS"},
}
SIA_APAC_KIND_LABELS={"AQ":"Quimioterapia","AR":"Radioterapia","ATD":"Terapia renal substitutiva","PS":"RAAS psicossocial"}

def _sia_reference_labels(uf: str):
    """CNES (state CADGER) and SIGTAP procedure names from the official SIA definition."""
    try:
        _,definition=archive_def("SIA","PA")
        if definition is None: return {},{}
        definition_rows,definition_columns,definition_selections,_,_=parse_def(definition,[{"name":"PA_CODUNI"},{"name":"PA_PROC_ID"}])
    except Exception:
        return {},{}
    options=definition_rows+definition_columns+definition_selections
    relation=f"cadger{uf.lower()}.dbf"
    establishment_option=next((item for item in options if item.get("field")=="PA_CODUNI" and PurePosixPath(str(item.get("relation") or "").replace("\\","/")).name.lower()==relation),None)
    procedure_option=next((item for item in options if item.get("field")=="PA_PROC_ID" and item.get("relation")),None)
    establishments={}
    if establishment_option:
        establishments=_report_relation_index(relation_mapping("SIA",{**establishment_option,"descField":"RAZ_SOCI"}),7)
        establishments.update(_report_relation_index(relation_mapping("SIA",establishment_option),7))
    procedures=_report_relation_index(relation_mapping("SIA",procedure_option),10) if procedure_option else {}
    return establishments,procedures

SIA_APAC_FILTERS={
    "apacManagerCode":(None,"Gestor da produção"),
    "apacManagement":({"state":"Gestão estadual","municipal":"Gestão municipal"},"Tipo de gestão"),
    "apacLegalNature":({"1":"Administração pública","2":"Entidade empresarial","3":"Entidade sem fins lucrativos","4":"Pessoa física"},"Natureza jurídica"),
    "apacSex":({"M":"Masculino","F":"Feminino"},"Sexo do paciente"),
    "apacAgeGroup":({"0-17":"0 a 17 anos","18-39":"18 a 39 anos","40-59":"40 a 59 anos","60+":"60 anos ou mais"},"Faixa etária do paciente"),
    "apacResidence":(None,"Município de residência do paciente"),
}

def _sia_apac_selected_filters(payload: dict[str,Any]) -> dict[str,set[str]]:
    selected={}
    for key,(allowed,label) in SIA_APAC_FILTERS.items():
        raw=payload.get(key) or []
        if isinstance(raw,(str,int)): raw=[raw]
        if not isinstance(raw,(list,tuple)) or len(raw)>6000: raise ValueError(f"O filtro {label.lower()} é inválido.")
        values={str(item).strip().upper() if key=="apacSex" else str(item).strip() for item in raw if str(item).strip()}
        if allowed is None:
            if any(not re.fullmatch(r"\d{6}",value) for value in values):
                message="Selecione códigos válidos de município gestor." if key=="apacManagerCode" else "Selecione municípios de residência válidos."
                raise ValueError(message)
            if key=="apacManagerCode":
                prefix=PREDEFINED_UF_CODES.get(str(payload.get("uf") or "").strip().upper())
                if not prefix or any(not value.startswith(prefix) or value==prefix+"9999" for value in values):
                    raise ValueError("Selecione gestores vinculados à unidade da Federação escolhida.")
        elif not values.issubset(allowed): raise ValueError(f"O filtro {label.lower()} contém uma categoria inválida.")
        if values: selected[key]=values
    return selected

def _sia_age_group(unit: str, number: str) -> str:
    unit=str(unit or "").strip(); digits=re.sub(r"\D","",str(number or ""))
    years=(int(digits) if digits else None) if unit=="4" else (100+int(digits or 0)) if unit=="5" else 0 if unit in {"0","1","2","3"} else None
    if years is None: return ""
    return "0-17" if years<18 else "18-39" if years<40 else "40-59" if years<60 else "60+"

def _sia_patient_key(value: str) -> str:
    raw=str(value or "").strip()
    # Blank or placeholder CNS (all the same character once ciphered) does not identify a person.
    return raw if len(raw)>=11 and len(set(raw))>1 else ""

def predefined_sia_apac(payload: dict[str,Any], progress=None):
    report_id=str(payload.get("predefinedReport") or "")
    spec=SIA_APAC_REPORTS[report_id]
    uf=str(payload.get("uf") or "").strip().upper()
    if uf not in PREDEFINED_UF_CODES: raise ValueError("Selecione uma unidade da Federação válida.")
    view=str(payload.get("predefinedView") or "summary")
    if view not in {"summary","detail"}: raise ValueError("A visualização solicitada não existe.")
    establishment=_report_code(str(payload.get("establishmentCode") or ""),7) if view=="detail" else ""
    if view=="detail" and not establishment: raise ValueError("Selecione um estabelecimento válido para detalhar.")
    municipality=str(payload.get("municipalityCode") or "").strip()
    if municipality and (not re.fullmatch(r"\d{6}",municipality) or municipality[:2]!=PREDEFINED_UF_CODES[uf]):
        raise ValueError("O município selecionado não pertence à unidade da Federação escolhida.")
    def component(raw_path,raw_dbf,expected_kind):
        source=safe_file(raw_path)
        relative=source.relative_to(UPLOADS).as_posix()
        system,kind,match=meta(source)
        if system!="SIA" or kind!=expected_kind or match.group("uf").upper()!=uf:
            raise ValueError(f"Selecione um arquivo SIA/{expected_kind} de {uf}.")
        dbf=safe_dbf(str(raw_dbf or converted_relative(relative)),relative)
        return {"kind":kind,"source":source,"relative":relative,"dbf":dbf,"year":2000+int(match.group("yy")),"month":int(match.group("mm"))}
    components=[component(payload.get("path",""),payload.get("dbfPath"),spec["kinds"][0])]
    extras=payload.get("extraSources") or []
    if not isinstance(extras,list) or len(extras)>len(spec["kinds"]): raise ValueError("Os arquivos adicionais informados são inválidos.")
    for extra in extras:
        if not isinstance(extra,dict) or extra.get("kind") not in spec["kinds"][1:]: raise ValueError("Os arquivos adicionais informados são inválidos.")
        item=component(extra.get("path",""),extra.get("dbfPath"),extra["kind"])
        if (item["year"],item["month"])!=(components[0]["year"],components[0]["month"]): raise ValueError("Os arquivos precisam ser da mesma competência.")
        components.append(item)
    year,month=components[0]["year"],components[0]["month"]
    present={item["kind"] for item in components}
    municipality_name=_report_label(payload.get("municipalityName") or "")[:80] if municipality else "Todos os municípios"
    selected_filters=_sia_apac_selected_filters(payload)
    identity={"filters":{key:sorted(values) for key,values in selected_filters.items()},"report":report_id+"-v2","sources":[cache_file_identity(item["source"])|{"dbf":cache_file_identity(item["dbf"])} for item in components],"view":view,"establishment":establishment,"uf":uf,"municipality":municipality}
    target=cache_target("predefined-reports",identity)
    cached=cache_read(target)
    if isinstance(cached,dict) and cached.get("ok") is True:
        if progress: progress(98,"Abrindo o relatório salvo neste computador")
        return cached
    if progress: progress(4,"Carregando nomes de estabelecimentos e procedimentos")
    establishment_names,procedure_names=_sia_reference_labels(uf)
    groups=defaultdict(lambda:{"patients":set(),"street":set(),"substance":set(),"apacs":defaultdict(int),"values":defaultdict(int),"initial":0,"deaths":0,"transfers":0,"actions":0,"records":0})
    value_decimals=2
    total_records=sum(dbf_layout(item["dbf"])[0] for item in components); done_before=0
    for item in components:
        count,_,_,fieldinfo=dbf_layout(item["dbf"])
        is_raas=item["kind"]=="PS"
        if is_raas: names=["CNES_EXEC","UFMUN","PA_PROC_ID","PA_QTDAPR","CNS_PAC","SIT_RUA","CIDPRI","SEXOPAC","TPIDADEPAC","IDADEPAC","NAT_JUR","GESTAO","MUNPAC"]
        else: names=["AP_CODUNI","AP_UFMUN","AP_PRIPAL","AP_VL_AP","AP_CNSPCN","AP_TPAPAC","AP_OBITO","AP_TRANSF","AP_SEXO","AP_COIDADE","AP_NUIDADE","AP_NATJUR","AP_GESTAO","AP_MUNPCN"]
        filter_fields={"sex":"SEXOPAC","ageUnit":"TPIDADEPAC","age":"IDADEPAC","nature":"NAT_JUR","management":"GESTAO","residence":"MUNPAC"} if is_raas else {"sex":"AP_SEXO","ageUnit":"AP_COIDADE","age":"AP_NUIDADE","nature":"AP_NATJUR","management":"AP_GESTAO","residence":"AP_MUNPCN"}
        missing=[name for name in names if name not in fieldinfo]
        if missing: raise ValueError(f"O arquivo {item['kind']} desta competência não contém os campos: "+", ".join(missing))
        if not is_raas: value_decimals=int(fieldinfo["AP_VL_AP"]["decimals"]) or 2
        quantity_decimals=int(fieldinfo["PA_QTDAPR"]["decimals"]) if is_raas else 0
        municipality_field="UFMUN" if is_raas else "AP_UFMUN"
        processed=[0]
        def scan(done,_total,offset=done_before,kind=item["kind"]):
            if progress: progress(min(94,6+int(88*(offset+done)/max(1,total_records))),f"Lendo {SIA_APAC_KIND_LABELS[kind].lower()} · {offset+done:,} de {total_records:,} registros".replace(",","."))
        for record in iter_dbf_fields(item["dbf"],names,pre_filter=(municipality_field,municipality) if municipality else None,processed_counter=processed,scan_callback=scan if progress else None):
            values=dict(zip(names,record))
            if selected_filters:
                checks={"apacSex":values[filter_fields["sex"]].strip().upper(),"apacAgeGroup":_sia_age_group(values[filter_fields["ageUnit"]],values[filter_fields["age"]]),
                    "apacLegalNature":values[filter_fields["nature"]].strip()[:1],"apacManagement":"state" if values[filter_fields["management"]].strip().endswith("0000") else "municipal",
                    "apacManagerCode":_report_code(values[filter_fields["management"]],6),
                    "apacResidence":re.sub(r"\D","",values[filter_fields["residence"]])[:6]}
                if any(checks[key] not in allowed for key,allowed in selected_filters.items()): continue
            cnes=_report_code(values["CNES_EXEC" if is_raas else "AP_CODUNI"],7)
            if not cnes or (view=="detail" and cnes!=establishment): continue
            procedure=_report_code(values["PA_PROC_ID" if is_raas else "AP_PRIPAL"],10)
            key=cnes if view=="summary" else (item["kind"],procedure)
            group=groups[key]; group["records"]+=1
            patient=_sia_patient_key(values["CNS_PAC" if is_raas else "AP_CNSPCN"])
            if patient: group["patients"].add(patient)
            if is_raas:
                group["actions"]+=scaled_integer(values["PA_QTDAPR"],quantity_decimals)//(10**quantity_decimals or 1)
                if patient and values["SIT_RUA"].strip().upper()=="S": group["street"].add(patient)
                cid=values["CIDPRI"].strip().upper()
                if patient and re.match(r"F1\d",cid): group["substance"].add(patient)
            else:
                group["apacs"][item["kind"]]+=1
                group["values"][item["kind"]]+=scaled_integer(values["AP_VL_AP"],value_decimals)
                group["initial"]+=int(values["AP_TPAPAC"].strip()=="1")
                group["deaths"]+=int(values["AP_OBITO"].strip()=="1")
                group["transfers"]+=int(values["AP_TRANSF"].strip()=="1")
        done_before+=count
    money=lambda cents: round(cents/(10**value_decimals),2)
    rows=[]
    for key,group in groups.items():
        if view=="summary":
            code=key; label=_report_label(establishment_names.get(code) or f"CNES {code}")
            row={"code":code,"cnes":code,"label":label,"cnesLabel":f"CNES {code}"}
        else:
            kind,code=key; label=_report_label(procedure_names.get(code) or "Descrição indisponível na referência oficial")
            row={"code":code,"label":label,"procedureCode":code,"kindName":SIA_APAC_KIND_LABELS[kind]}
        row["patients"]=len(group["patients"]); row["records"]=group["records"]
        if report_id=="sia-raas-caps":
            row.update({"actions":group["actions"],"streetPatients":len(group["street"]),"substancePatients":len(group["substance"])})
        else:
            row.update({"apacs":sum(group["apacs"].values()),"initial":group["initial"],"deaths":group["deaths"],"value":money(sum(group["values"].values()))})
            if report_id=="sia-apac-oncologia": row.update({"chemoApacs":group["apacs"].get("AQ",0),"radioApacs":group["apacs"].get("AR",0),"chemoValue":money(group["values"].get("AQ",0)),"radioValue":money(group["values"].get("AR",0))})
            else: row["transfers"]=group["transfers"]
        rows.append(row)
    sort_key="actions" if report_id=="sia-raas-caps" else "value"
    rows.sort(key=lambda row:(-row.get(sort_key,0),-row["patients"],row["label"].casefold()))
    def metric(key,label,kind="number",decimals=0): return {"id":key,"label":label,"metricId":key,"type":kind,"decimals":decimals}
    if view=="summary": primary={"id":"establishment","label":"ESTABELECIMENTO","kind":"primary","primaryField":"label","secondaryField":"cnesLabel","filterFields":["label","code"],"sortField":"label","type":"text","sticky":True}
    else: primary={"id":"procedure","label":"PROCEDIMENTO PRINCIPAL · SIGTAP","kind":"primary","primaryField":"label","secondaryField":"procedureCode","filterFields":["label","procedureCode"],"sortField":"label","type":"text","sticky":True}
    if report_id=="sia-raas-caps":
        metric_items=[metric("patients","PACIENTES DISTINTOS"),metric("actions","AÇÕES APROVADAS"),metric("records","REGISTROS RAAS"),metric("streetPatients","PACIENTES EM SITUAÇÃO DE RUA"),metric("substancePatients","PACIENTES COM CID F10–F19 · ÁLCOOL E DROGAS")]
    elif report_id=="sia-apac-oncologia":
        metric_items=[metric("patients","PACIENTES DISTINTOS"),metric("chemoApacs","APACs DE QUIMIOTERAPIA"),metric("radioApacs","APACs DE RADIOTERAPIA"),metric("initial","APACs INICIAIS"),metric("deaths","APACs COM ÓBITO"),metric("chemoValue","VALOR · QUIMIOTERAPIA","currency",2),metric("radioValue","VALOR · RADIOTERAPIA","currency",2),metric("value","VALOR APROVADO TOTAL","currency",2)]
    else:
        metric_items=[metric("patients","PACIENTES DISTINTOS"),metric("apacs","APACs"),metric("initial","APACs INICIAIS"),metric("deaths","APACs COM ÓBITO"),metric("transfers","APACs COM TRANSFERÊNCIA"),metric("value","VALOR APROVADO","currency",2)]
    columns=[primary]
    if view=="detail" and report_id=="sia-apac-oncologia": columns.append({"id":"kind","label":"TIPO DE APAC","field":"kindName","type":"text"})
    columns+=metric_items
    if view=="summary": columns.append({"id":"detail","label":"DETALHAR","kind":"action","actionLabel":"Procedimentos →"})
    patients_total=len(set().union(*(group["patients"] for group in groups.values()))) if groups else 0
    if report_id=="sia-raas-caps":
        kpis=[{"label":"PACIENTES DISTINTOS","value":{"value":patients_total}},{"label":"AÇÕES APROVADAS","value":{"value":sum(row["actions"] for row in rows)}},{"label":"ESTABELECIMENTOS" if view=="summary" else "PROCEDIMENTOS","value":{"value":len(rows)}},{"label":"PACIENTES EM SITUAÇÃO DE RUA","value":{"value":len(set().union(*(group["street"] for group in groups.values()))) if groups else 0}}]
    else:
        kpis=[{"label":"PACIENTES DISTINTOS","value":{"value":patients_total}},{"label":"APACs","value":{"value":sum(row["apacs"] for row in rows)}},{"label":"ESTABELECIMENTOS" if view=="summary" else "PROCEDIMENTOS","value":{"value":len(rows)}},{"label":"VALOR APROVADO","value":{"value":round(sum(row["value"] for row in rows),2),"decimals":2,"prefix":"R$ "}}]
    notes=[f"Fonte: SIA/SUS, arquivos {', '.join(item['source'].name for item in components)} de {month:02d}/{year}, {PREDEFINED_UF_NAMES[uf]}. O município filtra o local do estabelecimento (AP_UFMUN / UFMUN)."]
    if report_id=="sia-raas-caps":
        notes+=["Cada registro RAAS é um procedimento informado pelo CAPS no mês. Ações aprovadas somam a quantidade aprovada (PA_QTDAPR). A RAAS não traz valor: os CAPS são custeados por incentivo, e não por procedimento.",
            "Pacientes distintos usam o CNS cifrado pelo DATASUS, sem identificar a pessoa; registros sem CNS válido entram nas ações, mas não na contagem de pacientes. Somar meses conta a mesma pessoa mais de uma vez."]
    else:
        notes+=["Cada APAC é uma autorização de procedimento de alta complexidade apresentada no mês (inicial, continuidade ou única). APACs iniciais marcam o começo de um tratamento; óbito e transferência vêm do motivo de saída da APAC.",
            "Pacientes distintos usam o CNS cifrado pelo DATASUS, sem identificar a pessoa. Somar meses conta a mesma pessoa mais de uma vez. O valor é o aprovado na APAC (AP_VL_AP)."]
        if report_id=="sia-apac-oncologia" and "AR" not in present:
            notes.append("Não há arquivo de radioterapia (AR) desta competência para a UF; as colunas de radioterapia ficam zeradas.")
    applied=[]
    if selected_filters:
        try: municipality_labels=_sinan_ibge_municipalities()
        except Exception: municipality_labels={}
        for key,values in selected_filters.items():
            labels_map,label=SIA_APAC_FILTERS[key]
            names_list=[(municipality_labels.get(value) or f"Município {value}") if labels_map is None else labels_map[value] for value in sorted(values)]
            applied.append({"label":label,"value":", ".join(names_list[:3])+(f" e mais {len(names_list)-3}" if len(names_list)>3 else "")})
        notes.append("Filtros adicionais aplicados a cada registro: "+"; ".join(f"{item['label']}: {item['value']}" for item in applied)+". Gestão estadual = código do gestor terminado em 0000; natureza jurídica pelo primeiro dígito do código do CNES.")
    if not rows: notes.append("Nenhum registro atende ao recorte desta competência.")
    title=spec["title"]
    result={"ok":True,"report":report_id,"view":view,"flatTable":True,"file":" · ".join(item["source"].name for item in components),"path":components[0]["relative"],"year":year,"month":month,"uf":uf,"state":PREDEFINED_UF_NAMES[uf],"municipality":municipality_name,"municipalityCode":municipality or None,
        "establishmentCode":establishment or None,"establishmentName":_report_label(establishment_names.get(establishment) or f"CNES {establishment}") if establishment else None,
        "rows":rows,"records":sum(row["records"] for row in rows),"columns":columns,"metrics":[{"id":item["id"],"label":item["label"].capitalize(),"decimals":item["decimals"]} for item in metric_items],"kpis":kpis,"notes":notes,"filters":applied,
        "emptyStateMessage":f"Não há registros de {title.lower()} nesta competência para o recorte escolhido.","cachedAt":time.time()}
    if progress: progress(97,"Preparando a tabela")
    cache_write(target,result,max_bytes=20_000_000,keep=100)
    return result

def predefined_sia_pa_production(payload: dict[str,Any], progress=None):
    """Monthly state-level SIA production, with optional municipal and classification filters."""
    procedure_report=str(payload.get("predefinedReport") or "") == "sia-pa-procedimentos"
    if progress: progress(2,"Conferindo a base ambulatorial")
    source=safe_file(payload.get("path",""))
    relative=source.relative_to(UPLOADS).as_posix()
    system,kind,filename_match=meta(source)
    uf=str(payload.get("uf") or "PA").strip().upper()
    if uf not in PREDEFINED_UF_CODES:
        raise ValueError("Selecione uma unidade da Federação válida.")
    if system!="SIA" or kind!="PA" or filename_match.group("uf").upper()!=uf:
        raise ValueError(f"Selecione um arquivo de Produção Ambulatorial (PA) de {uf}.")
    dbf=safe_dbf(str(payload.get("dbfPath") or converted_relative(relative)),relative)
    view=str(payload.get("predefinedView") or "summary")
    if view not in {"summary","detail"}:
        raise ValueError("A visualização solicitada não existe.")
    procedure_code=""
    establishment=""
    if view=="detail" and procedure_report:
        procedure_code=_report_code(str(payload.get("procedureCode") or ""),10)
        if not procedure_code or len(re.sub(r"\D","",str(payload.get("procedureCode") or "")))!=10:
            raise ValueError("Selecione um procedimento SIGTAP válido para detalhar.")
    elif view=="detail":
        establishment=_report_code(str(payload.get("establishmentCode") or ""),7)
        if not establishment or len(re.sub(r"\D","",str(payload.get("establishmentCode") or "")))>7:
            raise ValueError("Selecione um estabelecimento válido para detalhar.")

    municipality=str(payload.get("municipalityCode") or "").strip()
    selected_filter_codes={}
    state_prefix=PREDEFINED_UF_CODES[uf]
    if municipality and (not municipality.isdigit() or len(municipality)!=6 or municipality[:2]!=state_prefix):
        raise ValueError("O município selecionado não pertence à unidade da Federação escolhida.")
    for spec in PREDEFINED_FILTER_SPECS:
        raw_values=payload.get(spec["code"]) or []
        if isinstance(raw_values,(str,int,float)): raw_values=[raw_values]
        if not isinstance(raw_values,(list,tuple)):
            raise ValueError(f"O filtro {spec['label'].lower()} é inválido.")
        if len(raw_values)>500:
            raise ValueError(f"Selecione no máximo 500 categorias em {spec['label'].lower()}.")
        codes=[]
        for raw_value in raw_values:
            raw=str(raw_value or "").strip()
            if not raw: continue
            if not re.fullmatch(rf"[A-Za-z0-9]{{1,{spec['width']}}}",raw):
                raise ValueError(f"O filtro {spec['label'].lower()} é inválido.")
            code=raw.upper().zfill(spec["width"])
            if spec.get("stateScoped") and not code.startswith(state_prefix):
                raise ValueError("O gestor selecionado não pertence à unidade da Federação escolhida.")
            codes.append(code)
        if codes: selected_filter_codes[spec["field"]]=sorted(set(codes))

    total_records,_,_,fieldinfo=dbf_layout(dbf)
    required=["PA_UFMUN","PA_CODUNI","PA_PROC_ID","PA_QTDAPR","PA_QTDPRO","PA_VALAPR","PA_VALPRO"]
    required.extend(selected_filter_codes)
    missing=[field for field in required if field not in fieldinfo]
    if missing:
        raise ValueError("Esta competência não contém todos os campos necessários ao relatório: "+", ".join(missing))

    if progress: progress(5,"Carregando as descrições oficiais de CNES e SIGTAP")
    defname,definition=archive_def("SIA","PA")
    if definition is None:
        raise RuntimeError("A definição oficial da produção ambulatorial não está disponível.")
    definition_rows,definition_columns,definition_selections,_,_=parse_def(
        definition,[{"name":name,**info} for name,info in fieldinfo.items()]
    )
    all_options=definition_rows+definition_columns+definition_selections
    # The official SIA definition contains one CADGER relation per UF. Selecting
    # the first PA_CODUNI relation would always resolve against AC, regardless
    # of the state being tabulated. Match the state-specific CNES reference.
    establishment_relation=f"cadger{uf.lower()}.dbf"
    establishment_option=next((item for item in all_options if item.get("field")=="PA_CODUNI" and PurePosixPath(str(item.get("relation") or "").replace("\\","/")).name.lower()==establishment_relation),None)
    procedure_option=next((item for item in all_options if item.get("field")=="PA_PROC_ID" and item.get("relation")),None)
    complexity_option=next((item for item in all_options if item.get("field")=="PA_NIVCPL" and item.get("relation")),None)
    # PA_TPFIN is marked as an auxiliary field (X) in the official DEF, so it
    # is not returned by parse_def's line/column options. Its official CNV is
    # still the correct label source for showing MAC/FAEC in the detail table.
    financing_option={"field":"PA_TPFIN","relation":"CNV/FINANC.CNV"} if "PA_TPFIN" in fieldinfo else None
    selected_filter_names={}
    for spec in PREDEFINED_FILTER_SPECS:
        option=next((item for item in all_options if item.get("field")==spec["field"] and item.get("relation","").lower()==spec["relation"].lower()),None)
        if option is None and spec.get("auxiliaryRelation"):
            option={"field":spec["field"],"relation":spec["relation"]}
        selected_codes=selected_filter_codes.get(spec["field"],[])
        if not selected_codes: continue
        valid=_report_exact_relation_index(relation_mapping("SIA",option),spec["width"]) if option else {}
        if any(selected_code not in valid for selected_code in selected_codes):
            raise ValueError(f"Uma das categorias de {spec['label'].lower()} não consta na definição oficial desta base.")
        selected_filter_names[spec["key"]]=[_report_label(valid[selected_code]) for selected_code in selected_codes]
    establishment_labels=_report_relation_index(relation_mapping("SIA",establishment_option),7) if establishment_option else {}
    establishment_legal_labels=_report_relation_index(relation_mapping("SIA",{**establishment_option,"descField":"RAZ_SOCI"}),7) if establishment_option else {}
    def establishment_label(code):
        return _report_label(establishment_labels.get(code) or establishment_legal_labels.get(code) or f"CNES {code}")
    procedure_labels=_report_relation_index(relation_mapping("SIA",procedure_option),10) if procedure_option else {}
    complexity_labels=relation_mapping("SIA",complexity_option) if view=="detail" and not procedure_report and complexity_option else {}

    sigtap_filter,sigtap_source=_sigtap_procedure_filter(payload,2000+int(filename_match.group("yy")),int(filename_match.group("mm")),fieldinfo,"PA_PROC_ID",dbf)
    archive=UPLOADS/"DEFINICOES"/"originais"/"TAB_SIA.zip"
    sigtap_catalog_status=None
    sigtap_catalog_warning=""
    if procedure_report:
        try:
            if progress: progress(7,"Consultando o SIGTAP oficial da competência")
            _,sigtap_catalog_status,sigtap_catalog_warning=sigtap_procedure_metadata(f"{2000+int(filename_match.group('yy')):04d}{int(filename_match.group('mm')):02d}",[])
        except Exception as exc:
            sigtap_catalog_warning=f"A tabela SIGTAP desta competência não pôde ser carregada ({str(exc)[:240]}). Os códigos e nomes preservados na definição SIA continuam disponíveis."
    identity={"report":"sia-pa-procedures-v1" if procedure_report else "sia-pa-production-v6","source":cache_file_identity(source),"dbf":cache_file_identity(dbf),"definition":cache_file_identity(archive),"view":view,"establishment":establishment,"procedure":procedure_code,"uf":uf,"municipality":municipality,"filters":selected_filter_codes,"sigtap":payload.get("sigtapFilters"),"sigtapVersion":(sigtap_source.get("sha256") if sigtap_source else None) or (sigtap_catalog_status or {}).get("sha256"),"sigtapAuditVersion":1}
    target=cache_target("predefined-reports",identity)
    cached=cache_read(target)
    if isinstance(cached,dict) and cached.get("ok") is True:
        if progress: progress(98,"Abrindo o relatório salvo neste computador")
        return cached

    filters=[]
    if municipality: filters.append(("PA_UFMUN",municipality))
    filters.extend(selected_filter_codes.items())
    if procedure_report and view=="detail": filters.append(("PA_PROC_ID",procedure_code))
    if sigtap_filter: filters.append(sigtap_filter)
    municipality_name=str(payload.get("municipalityName") or "").strip()[:80] if municipality else "Todos os municípios"
    for spec in PREDEFINED_FILTER_SPECS:
        if spec["key"] not in selected_filter_names: continue
        selected_filter_names[spec["key"]]=[value[:100] for value in selected_filter_names[spec["key"]]]
    def filter_name_summary(names):
        if len(names)<=3: return ", ".join(names)
        return ", ".join(names[:2])+f" e mais {len(names)-2}"
    manager_codes=selected_filter_codes.get("PA_GESTAO",[])
    legal_nature_codes=selected_filter_codes.get("PA_NAT_JUR",[])
    manager_names=selected_filter_names.get("manager",[])
    legal_nature_names=selected_filter_names.get("legalNature",[])
    manager_name=filter_name_summary(manager_names) if manager_names else "Todos os gestores"
    legal_nature_name=filter_name_summary(legal_nature_names) if legal_nature_names else "Todas as naturezas jurídicas"
    filter_summary=[{"label":spec["label"],"value":filter_name_summary(selected_filter_names[spec["key"]])} for spec in PREDEFINED_FILTER_SPECS if spec["key"] in selected_filter_names]
    if progress: progress(12,"Somando a produção do recorte selecionado")
    group_field=("PA_PROC_ID" if view=="summary" else "PA_CODUNI") if procedure_report else ("PA_CODUNI" if view=="summary" else "PA_PROC_ID")
    names=list(dict.fromkeys([group_field,"PA_CODUNI","PA_QTDAPR","PA_QTDPRO","PA_VALAPR","PA_VALPRO"]))
    has_complexity=view=="detail" and not procedure_report and "PA_NIVCPL" in fieldinfo
    has_financing=(procedure_report or view=="detail") and financing_option is not None
    if has_complexity: names.append("PA_NIVCPL")
    if has_financing: names.append("PA_TPFIN")
    positions={name:index for index,name in enumerate(names)}
    decimals={name:int(fieldinfo[name]["decimals"]) for name in ("PA_QTDAPR","PA_QTDPRO","PA_VALAPR","PA_VALPRO")}
    sums=defaultdict(lambda:[0,0,0,0,0,0,0,0,set()])
    processed=[0]
    scope=" · ".join(part for part in (municipality_name if municipality else PREDEFINED_UF_NAMES[uf],*(filter_name_summary(selected_filter_names[spec["key"]]) for spec in PREDEFINED_FILTER_SPECS if spec["key"] in selected_filter_names)) if part)
    def scan_progress(done,_total):
        if progress and total_records:
            progress(min(94,12+int(82*done/total_records)),f"Lendo registros · {done:,} de {total_records:,} · {scope}".replace(",","."))
    for _,record in iter_dbf_fields(
        dbf,names,with_index=True,pre_filter=filters or None,processed_counter=processed,scan_callback=scan_progress if progress else None
    ):
        cnes=_report_code(record[positions["PA_CODUNI"]],7)
        if not cnes or (view=="detail" and not procedure_report and cnes!=establishment):
            continue
        code=_report_code(record[positions[group_field]],10 if group_field=="PA_PROC_ID" else 7)
        if not code:
            continue
        q_presented=scaled_integer(record[positions["PA_QTDPRO"]],decimals["PA_QTDPRO"])
        q_approved=scaled_integer(record[positions["PA_QTDAPR"]],decimals["PA_QTDAPR"])
        v_presented=scaled_integer(record[positions["PA_VALPRO"]],decimals["PA_VALPRO"])
        v_approved=scaled_integer(record[positions["PA_VALAPR"]],decimals["PA_VALAPR"])
        complexity_code=record[positions["PA_NIVCPL"]].strip() if has_complexity else ""
        financing_code=_report_code(record[positions["PA_TPFIN"]],2) if has_financing else ""
        if procedure_report:
            group_key=code
        elif view=="detail":
            group_key=(code,complexity_code,financing_code)
        else:
            group_key=code
        row=sums[group_key]
        row[0]+=q_approved
        row[1]+=q_presented
        row[2]+=v_approved
        row[3]+=v_presented
        row[4]+=max(0,q_presented-q_approved)
        row[5]+=max(0,v_presented-v_approved)
        row[6]+=int(q_presented>0 and q_approved==0)
        row[7]+=1
        if financing_code: row[8].add(financing_code)
    metrics=[
        {"id":"qtd_aprovada","label":"Quantidade aprovada","decimals":decimals["PA_QTDAPR"]},
        {"id":"qtd_apresentada","label":"Quantidade apresentada","decimals":decimals["PA_QTDPRO"]},
        {"id":"valor_aprovado","label":"Valor aprovado","decimals":decimals["PA_VALAPR"]},
        {"id":"valor_apresentado","label":"Valor apresentado","decimals":decimals["PA_VALPRO"]},
        {"id":"qtd_glosada","label":"Glosa de quantidade","decimals":max(decimals["PA_QTDPRO"],decimals["PA_QTDAPR"])},
        {"id":"valor_glosado","label":"Glosa de valor","decimals":max(decimals["PA_VALPRO"],decimals["PA_VALAPR"])},
        {"id":"sem_aprovacao","label":"Rejeições¹","decimals":0},
    ]
    if procedure_report:
        metrics=metrics[:-1]
    metric_indexes=(0,1,2,3,4,5) if procedure_report else (0,1,2,3,4,5,6)
    totals=[sum(values[index] for values in sums.values()) for index in metric_indexes]
    rows=[]
    sortable_rows=[]
    financing_labels=relation_mapping("SIA",financing_option) if has_financing else {}
    sigtap_metadata={}
    if procedure_report and sigtap_catalog_status:
        codes=[str(key) for key in sums if isinstance(key,str) and re.fullmatch(r"\d{10}",key)] if view=="summary" else [procedure_code]
        try:
            sigtap_metadata,_,sigtap_catalog_warning=sigtap_procedure_metadata(f"{2000+int(filename_match.group('yy')):04d}{int(filename_match.group('mm')):02d}",codes)
        except Exception as exc:
            sigtap_catalog_warning=f"A complementação SIGTAP não ficou disponível: {str(exc)[:240]}"
    for group_key,values in sums.items():
        if procedure_report:
            code=group_key
            complexity_label=""
            financing_label=""
        elif view=="detail":
            code,complexity_code,financing_code=group_key
            complexity_label=_report_label(str(cnv_label(complexity_labels,complexity_code) or "").strip()) if complexity_code else "Não informado"
            financing_label=(_report_label(str(cnv_label(financing_labels,financing_code) or "").strip()) if financing_code else "Não informado") if has_financing else "Não disponível na base"
        else:
            code=group_key
            complexity_label="Complexidade não disponível" if view=="detail" else ""
            financing_label="Financiamento não disponível" if view=="detail" else ""
        if procedure_report:
            if view=="summary":
                official=sigtap_metadata.get(code,{})
                label=_report_label(official.get("name") or procedure_labels.get(code) or "Descrição indisponível na referência oficial")
                group_label=_report_label(official.get("group") or "Não identificado no SIGTAP")
                subgroup_label=_report_label(official.get("subgroup") or "Não identificado no SIGTAP")
                sigtap_financing_label=_report_label(official.get("financing") or "Não informado no SIGTAP")
                actual_financing=sorted({_report_label(str(cnv_label(financing_labels,fin_code) or "")) for fin_code in values[8] if cnv_label(financing_labels,fin_code)})
                row={"code":code,"label":label,"group":group_label,"subgroup":subgroup_label,"sigtapFinancing":sigtap_financing_label,
                    "financing":" · ".join(actual_financing) if actual_financing else ("Não disponível na base" if not has_financing else "Não informado"),
                    "values":[scaled_text(values[index],metric["decimals"]) for index,metric in zip(metric_indexes,metrics)],"records":values[7]}
            else:
                label=establishment_label(code)
                actual_financing=sorted({_report_label(str(cnv_label(financing_labels,fin_code) or "")) for fin_code in values[8] if cnv_label(financing_labels,fin_code)})
                row={"code":code,"label":label,"financing":" · ".join(actual_financing) if actual_financing else ("Não disponível na base" if not has_financing else "Não informado"),
                    "values":[scaled_text(values[index],metric["decimals"]) for index,metric in zip(metric_indexes,metrics)],"records":values[7]}
        else:
            label=establishment_label(code) if view=="summary" else _report_label(procedure_labels.get(code) or "Descrição indisponível na referência oficial")
            row={"code":code,"label":label,"values":[scaled_text(values[index],metric["decimals"]) for index,metric in zip(metric_indexes,metrics)],"records":values[7]}
        if not procedure_report and view=="detail": row.update({"complexity":complexity_label,"financing":financing_label})
        sort_measure=values[2]
        sortable_rows.append((-int(sort_measure),label.casefold(),code,(complexity_label.casefold(),financing_label.casefold()),row))
    sortable_rows.sort(key=lambda item:item[:4])
    rows=[item[4] for item in sortable_rows]
    total_values=[scaled_text(value,metric["decimals"]) for value,metric in zip(totals,metrics)]
    report_metrics=metrics
    if procedure_report:
        report_metrics=[{**item,"label":item["label"].replace("Glosa de ","Diferença positiva · ")} for item in metrics]
    result={
        "ok":True,"report":"sia-pa-procedimentos" if procedure_report else "sia-pa-producao","view":view,"file":source.name,"path":relative,
        "year":2000+int(filename_match.group("yy")),"month":int(filename_match.group("mm")),"uf":uf,"state":PREDEFINED_UF_NAMES[uf],
        "municipality":municipality_name,"municipalityCode":municipality or None,"manager":manager_name,"managerCode":manager_codes[0] if len(manager_codes)==1 else None,
        "managerCodes":manager_codes,"legalNature":legal_nature_name,"legalNatureCode":legal_nature_codes[0] if len(legal_nature_codes)==1 else None,"legalNatureCodes":legal_nature_codes,"establishmentCode":establishment or None,
        "filters":filter_summary,
        "establishmentName":(sigtap_metadata.get(procedure_code,{}).get("name") or procedure_labels.get(procedure_code) or f"Procedimento SIGTAP {procedure_code}") if procedure_report and view=="detail" else (establishment_label(establishment) if establishment else None),
        "dimensionLabel":("Procedimento · SIGTAP" if view=="summary" else "Estabelecimento") if procedure_report else ("Estabelecimento" if view=="summary" else "Código SIGTAP · Procedimento"),
        "secondaryPrefix":("SIGTAP " if view=="summary" else "CNES ") if procedure_report else None,
        "summaryDimensions":([{"id":"group","label":"Grupo SIGTAP"},{"id":"subgroup","label":"Subgrupo SIGTAP"},{"id":"sigtapFinancing","label":"Financiamento SIGTAP"}]+([{"id":"financing","label":"Financiamento registrado · SIA"}] if has_financing else [])) if procedure_report and view=="summary" else [],
        "detailDimensions":[{"id":"financing","label":"Financiamento registrado · SIA"}] if procedure_report and view=="detail" and has_financing else ([{"id":"complexity","label":"Complexidade"},{"id":"financing","label":"Financiamento (MAC/FAEC)"}] if view=="detail" else []),
        "metrics":report_metrics,"totals":total_values,"records":sum(values[7] for values in sums.values()),"rows":rows,
        "notes":(["Grupo, subgrupo e financiamento SIGTAP descrevem o cadastro oficial da competência. “Financiamento registrado · SIA” vem do campo da produção ambulatorial e pode reunir mais de uma modalidade quando o procedimento aparece com fontes diferentes.","As diferenças mostradas são comparações entre valores apresentados e aprovados na base PA; não devem ser interpretadas automaticamente como glosa oficial."] if procedure_report else ["No detalhamento, um mesmo procedimento pode aparecer em mais de uma linha quando houver diferenças de complexidade ou financiamento (MAC/FAEC).","Glosas são calculadas pela diferença positiva entre o apresentado e o aprovado.","¹ A base PA não tem um campo separado de rejeição. O indicador conta as linhas com quantidade apresentada maior que zero e quantidade aprovada igual a zero; não representa um total oficial de registros rejeitados."]),
    }
    if procedure_report and sigtap_catalog_warning:
        result["notes"].append(sigtap_catalog_warning)
    _attach_sigtap_source(result,sigtap_source)
    if progress: progress(97,"Finalizando totais e descrições")
    cache_write(target,result,max_bytes=25_000_000,keep=30)
    return result

def predefined_sih_rd_production(payload: dict[str,Any], progress=None):
    """Monthly SIH/RD production by hospital, with official optional filters."""
    if progress: progress(2,"Conferindo a base de AIHs")
    source=safe_file(payload.get("path",""))
    relative=source.relative_to(UPLOADS).as_posix()
    system,kind,filename_match=meta(source)
    uf=str(payload.get("uf") or "PA").strip().upper()
    if uf not in PREDEFINED_UF_CODES:
        raise ValueError("Selecione uma unidade da Federação válida.")
    if system!="SIH" or kind!="RD" or filename_match.group("uf").upper()!=uf:
        raise ValueError(f"Selecione um arquivo de AIH reduzida (RD) de {uf}.")
    dbf=safe_dbf(str(payload.get("dbfPath") or converted_relative(relative)),relative)
    view=str(payload.get("predefinedView") or "summary")
    if view not in {"summary","detail"}:
        raise ValueError("A visualização solicitada não existe.")
    establishment=_report_code(str(payload.get("establishmentCode") or ""),7) if view=="detail" else ""
    if view=="detail" and (not establishment or len(re.sub(r"\D","",str(payload.get("establishmentCode") or "")))>7):
        raise ValueError("Selecione um estabelecimento válido para detalhar.")

    municipality=str(payload.get("municipalityCode") or "").strip()
    if municipality and (not municipality.isdigit() or len(municipality)!=6 or municipality[:2]!=PREDEFINED_UF_CODES[uf]):
        raise ValueError("O município selecionado não pertence à unidade da Federação escolhida.")

    total_records,_,_,fieldinfo=dbf_layout(dbf)
    defname,definition=archive_def("SIH","RD")
    if definition is None:
        raise RuntimeError("A definição oficial de AIH reduzida não está disponível.")
    definition_options=_report_definition_options(definition)
    def exact_option(field, relation):
        return next((item for item in definition_options if item.get("field")==field and item.get("relation","").lower()==relation.lower()),None)
    cnes_relation=f"DBF/TCNES{uf}.DBF"
    cnes_option=next((item for item in definition_options if item.get("field")=="CNES" and PurePosixPath(item.get("relation","")).name.lower()==PurePosixPath(cnes_relation).name.lower()),None)
    procedure_option=exact_option("PROC_REA","DBF/TB_SIGTAW.DBF")
    if not cnes_option or not procedure_option:
        raise RuntimeError("A definição oficial não contém as referências de hospitais e procedimentos necessárias ao relatório.")

    selected_filter_codes={}
    selected_filter_names={}
    for spec in PREDEFINED_SIH_FILTER_SPECS:
        raw_values=payload.get(spec["field"]) or []
        if not raw_values: continue
        option=exact_option(spec["field"],spec["relation"])
        if not option:
            raise ValueError(f"O filtro {spec['label'].lower()} não existe na definição oficial desta base.")
        mapping=relation_mapping("SIH",option)
        codes=_report_expand_filter_values(raw_values,spec,mapping)
        if codes:
            selected_filter_codes[spec["field"]]=codes
            selected_names=sorted({_report_label(cnv_label(mapping,code)) for code in codes if cnv_label(mapping,code)})
            selected_filter_names[spec["key"]]=selected_names

    required=["CNES","N_AIH","PROC_REA","VAL_TOT","VAL_SH","VAL_SP"]
    if municipality: required.append("MUNIC_MOV")
    required.extend(selected_filter_codes)
    missing=[field for field in required if field not in fieldinfo]
    if missing:
        raise ValueError("Esta competência não contém os campos necessários ao relatório: "+", ".join(missing))

    if progress: progress(6,"Carregando nomes de hospitais e procedimentos SIGTAP")
    cnes_labels=_report_relation_index(relation_mapping("SIH",cnes_option),7)
    procedure_labels=_report_relation_index(relation_mapping("SIH",procedure_option),10)
    filter_mappings={}
    for spec in PREDEFINED_SIH_FILTER_SPECS:
        option=exact_option(spec["field"],spec["relation"])
        filter_mappings[spec["field"]]=relation_mapping("SIH",option) if option else {}
    def hospital_label(code):
        return _report_label(cnes_labels.get(code) or f"CNES {code}")

    sigtap_filter,sigtap_source=_sigtap_procedure_filter(payload,2000+int(filename_match.group("yy")),int(filename_match.group("mm")),fieldinfo,"PROC_REA",dbf)
    archive=UPLOADS/"DEFINICOES"/"originais"/"TAB_SIH.zip"
    identity={"report":"sih-rd-production-v1","source":cache_file_identity(source),"dbf":cache_file_identity(dbf),"definition":cache_file_identity(archive),"view":view,"establishment":establishment,"uf":uf,"municipality":municipality,"filters":selected_filter_codes,"sigtap":payload.get("sigtapFilters"),"sigtapVersion":sigtap_source.get("sha256") if sigtap_source else None,"sigtapAuditVersion":1}
    target=cache_target("predefined-reports",identity)
    cached=cache_read(target)
    if isinstance(cached,dict) and cached.get("ok") is True:
        if progress: progress(98,"Abrindo o relatório salvo neste computador")
        return cached

    for spec in PREDEFINED_SIH_FILTER_SPECS:
        if spec["key"] in selected_filter_names:
            selected_filter_names[spec["key"]]=[value[:120] for value in selected_filter_names[spec["key"]]]
    def filter_name_summary(names):
        if len(names)<=3: return ", ".join(names)
        return ", ".join(names[:2])+f" e mais {len(names)-2}"
    filter_summary=[{"label":spec["label"],"value":filter_name_summary(selected_filter_names[spec["key"]])} for spec in PREDEFINED_SIH_FILTER_SPECS if spec["key"] in selected_filter_names]
    municipality_name=str(payload.get("municipalityName") or "").strip()[:80] if municipality else "Todos os municípios"
    filters=[]
    if municipality: filters.append(("MUNIC_MOV",municipality))
    filters.extend(selected_filter_codes.items())
    if sigtap_filter: filters.append(sigtap_filter)
    if progress: progress(12,"Somando AIHs e valores do recorte selecionado")

    group_field="CNES" if view=="summary" else "PROC_REA"
    names=list(dict.fromkeys([group_field,"CNES","N_AIH","PROC_REA","VAL_TOT","VAL_SH","VAL_SP",*("COMPLEX","FINANC","FAEC_TP")]))
    names=[name for name in names if name in fieldinfo]
    positions={name:index for index,name in enumerate(names)}
    decimals={name:int(fieldinfo[name]["decimals"]) for name in ("VAL_TOT","VAL_SH","VAL_SP")}
    sums=defaultdict(lambda:[0,0,0,0])
    processed=[0]
    selected_names=[name for spec in PREDEFINED_SIH_FILTER_SPECS if spec["key"] in selected_filter_names for name in selected_filter_names[spec["key"]]]
    scope=" · ".join(part for part in (municipality_name if municipality else PREDEFINED_UF_NAMES[uf],*selected_names[:3]) if part)
    def scan_progress(done,_total):
        if progress and total_records:
            percent=min(94,12+int(82*done/total_records))
            progress(percent,f"Lendo registros de AIH · {done:,} de {total_records:,} · {scope}".replace(",","."))

    for _,record in iter_dbf_fields(dbf,names,with_index=True,pre_filter=filters or None,processed_counter=processed,scan_callback=scan_progress if progress else None):
        cnes=_report_code(record[positions["CNES"]],7)
        if not cnes or (view=="detail" and cnes!=establishment): continue
        if not str(record[positions["N_AIH"]] or "").strip(): continue
        procedure=_report_code(record[positions["PROC_REA"]],10)
        complexity=_report_code(record[positions["COMPLEX"]],2) if "COMPLEX" in positions else ""
        financing=_report_code(record[positions["FINANC"]],2) if "FINANC" in positions else ""
        faec_type=_report_code(record[positions["FAEC_TP"]],6) if "FAEC_TP" in positions else ""
        group_key=cnes if view=="summary" else (procedure,complexity,financing,faec_type)
        values=sums[group_key]
        values[0]+=1
        values[1]+=scaled_integer(record[positions["VAL_TOT"]],decimals["VAL_TOT"])
        values[2]+=scaled_integer(record[positions["VAL_SH"]],decimals["VAL_SH"])
        values[3]+=scaled_integer(record[positions["VAL_SP"]],decimals["VAL_SP"])

    metrics=[
        {"id":"qtd_aih","label":"AIHs processadas","decimals":0},
        {"id":"valor_total","label":"Valor total AIH","decimals":decimals["VAL_TOT"]},
        {"id":"valor_sh","label":"Serviços hospitalares","decimals":decimals["VAL_SH"]},
        {"id":"valor_sp","label":"Serviços profissionais","decimals":decimals["VAL_SP"]},
    ]
    totals=[sum(values[index] for values in sums.values()) for index in range(4)]
    complexity_labels=filter_mappings.get("COMPLEX",{})
    financing_labels=filter_mappings.get("FINANC",{})
    faec_labels=filter_mappings.get("FAEC_TP",{})
    sortable_rows=[]
    for group_key,values in sums.items():
        if view=="summary":
            code=group_key
            label=hospital_label(code)
            dimension_values={}
        else:
            procedure,complexity,financing,faec_type=group_key
            code=procedure
            label=_report_label(procedure_labels.get(code) or "Procedimento principal sem descrição oficial") if code else "Procedimento principal não informado"
            dimension_values={
                "complexity":_report_label(cnv_label(complexity_labels,complexity)) if complexity else "Não informado",
                "financing":_report_label(cnv_label(financing_labels,financing)) if financing else "Não informado",
                "faecType":_report_label(cnv_label(faec_labels,faec_type)) if faec_type else "Não se aplica / não informado",
            }
        row={"code":code,"label":label,"values":[scaled_text(values[index],metric["decimals"]) for index,metric in enumerate(metrics)],"records":values[0],**dimension_values}
        sortable_rows.append((-values[1],label.casefold(),code,tuple(dimension_values.values()),row))
    sortable_rows.sort(key=lambda item:item[:4])
    rows=[item[4] for item in sortable_rows]
    result={
        "ok":True,"report":"sih-rd-producao","view":view,"file":source.name,"path":relative,
        "year":2000+int(filename_match.group("yy")),"month":int(filename_match.group("mm")),"uf":uf,"state":PREDEFINED_UF_NAMES[uf],
        "municipality":municipality_name,"municipalityCode":municipality or None,"establishmentCode":establishment or None,
        "establishmentName":hospital_label(establishment) if establishment else None,"filters":filter_summary,
        "dimensionLabel":"Estabelecimento hospitalar" if view=="summary" else "Procedimento principal · SIGTAP",
        "detailDimensions":[{"id":"complexity","label":"Complexidade"},{"id":"financing","label":"Financiamento"},{"id":"faecType","label":"Subtipo FAEC"}],
        "metrics":metrics,"totals":[scaled_text(value,metric["decimals"]) for value,metric in zip(totals,metrics)],
        "records":sum(values[0] for values in sums.values()),"rows":rows,
        "notes":[
            "Este relatório usa o SIH/RD: cada registro representa uma AIH processada na competência e no local de internação. AIHs de continuidade podem ser renovadas em competências sucessivas; por isso, o total mensal não equivale necessariamente a internações únicas.",
            "O filtro de município usa o campo MUNIC_MOV (município da internação), não o município de residência do paciente.",
            "O detalhamento apresenta o procedimento principal da AIH. Procedimentos especiais e secundários não são abertos como itens independentes nesta versão.",
            "Os valores hospitalares e profissionais aparecem também separados para consulta. O valor total é o montante da AIH; não some novamente as parcelas ao total.",
            "Arquivos de AIH rejeitada ou com erro (RJ/ER) não entram nesta soma; esta tabulação não calcula glosas ou rejeições.",
        ],
    }
    _attach_sigtap_source(result,sigtap_source)
    if progress: progress(97,"Finalizando totais e descrições oficiais")
    cache_write(target,result,max_bytes=25_000_000,keep=30)
    return result

def predefined_sih_admission_flow(payload: dict[str,Any], progress=None):
    """Aggregate processed SIH/RD admissions by residence, destination and hospital."""
    if progress: progress(2,"Conferindo a base de AIHs processadas")
    source=safe_file(payload.get("path",""))
    relative=source.relative_to(UPLOADS).as_posix()
    system,kind,filename_match=meta(source)
    view=str(payload.get("predefinedView") or "summary")
    if view not in {"summary","detail"}:
        raise ValueError("A visualização solicitada não existe.")
    uf=str(payload.get("uf") or "PA").strip().upper()
    if uf not in PREDEFINED_UF_CODES:
        raise ValueError("Selecione uma unidade da Federação válida.")
    if system!="SIH" or kind!="RD" or filename_match.group("uf").upper()!=uf:
        raise ValueError(f"Selecione um arquivo de AIH reduzida (RD) de {uf}.")
    dbf=safe_dbf(str(payload.get("dbfPath") or converted_relative(relative)),relative)
    municipality=str(payload.get("municipalityCode") or "").strip()
    if municipality and (not municipality.isdigit() or len(municipality)!=6 or municipality[:2]!=PREDEFINED_UF_CODES[uf]):
        raise ValueError("O município de internação selecionado não pertence à unidade da Federação escolhida.")
    origin_code=destination_code=establishment=""
    if view=="detail":
        origin_raw=re.sub(r"\D","",str(payload.get("originMunicipalityCode") or ""))
        destination_raw=re.sub(r"\D","",str(payload.get("destinationMunicipalityCode") or ""))
        establishment_raw=re.sub(r"\D","",str(payload.get("establishmentCode") or ""))
        if len(origin_raw)!=6 or len(destination_raw)!=6 or not 1<=len(establishment_raw)<=7:
            raise ValueError("A origem, o destino e o estabelecimento desta rota precisam ser informados para detalhar.")
        origin_code=origin_raw
        destination_code=destination_raw
        establishment=establishment_raw.zfill(7)
        if destination_code[:2]!=PREDEFINED_UF_CODES[uf]:
            raise ValueError("O município de destino não pertence à unidade da Federação escolhida.")
        if municipality and municipality!=destination_code:
            raise ValueError("O destino desta rota não corresponde ao município selecionado.")

    total_records,_,_,fieldinfo=dbf_layout(dbf)
    archive=UPLOADS/"DEFINICOES"/"originais"/"TAB_SIH.zip"
    _,definition=archive_def("SIH","RD")
    if definition is None:
        raise RuntimeError("A definição oficial de AIH reduzida não está disponível.")
    options=_report_definition_options(definition)
    def exact_option(field,relation):
        return next((item for item in options if item.get("field")==field and item.get("relation","").lower()==relation.lower()),None)
    cnes_relation=f"TCNES{uf}.DBF"
    cnes_option=next((item for item in options if item.get("field")=="CNES" and PurePosixPath(item.get("relation","").replace("\\","/")).name.lower()==cnes_relation.lower()),None)
    residence_option=exact_option("MUNIC_RES","CNV/br_municip.cnv")
    destination_option=exact_option("MUNIC_MOV","CNV/br_municip.cnv")
    if not cnes_option or not residence_option or not destination_option:
        raise RuntimeError("A definição oficial do SIH não contém as referências de município de residência, município de internação e CNES necessárias ao fluxo.")

    selected_filter_codes={}
    selected_filter_names={}
    for spec in PREDEFINED_SIH_FILTER_SPECS:
        raw_values=payload.get(spec["field"]) or []
        if not raw_values: continue
        option=exact_option(spec["field"],spec["relation"])
        if not option:
            raise ValueError(f"O filtro {spec['label'].lower()} não existe na definição oficial desta base.")
        mapping=relation_mapping("SIH",option)
        codes=_report_expand_filter_values(raw_values,spec,mapping)
        if codes:
            selected_filter_codes[spec["field"]]=codes
            selected_filter_names[spec["key"]]=sorted({_report_label(cnv_label(mapping,code)) for code in codes if cnv_label(mapping,code)})

    required={"CNES","N_AIH","MUNIC_RES","MUNIC_MOV","VAL_TOT",*selected_filter_codes}
    missing=sorted(required-fieldinfo.keys())
    if missing:
        raise ValueError("Esta competência não contém os campos necessários ao fluxo de internações: "+", ".join(missing))

    detail_fields={"DT_INTER","DT_SAIDA","PROC_REA"}
    if view=="detail":
        missing_detail=sorted(detail_fields-fieldinfo.keys())
        if missing_detail:
            raise ValueError("Esta competência não contém os campos necessários ao detalhamento da AIH: "+", ".join(missing_detail))

    if progress: progress(6,"Carregando nomes de estabelecimentos e municípios")
    cnes_labels=_report_relation_index(relation_mapping("SIH",cnes_option),7)
    municipality_mapping=relation_mapping("SIH",residence_option)
    municipality_labels=_report_relation_index(municipality_mapping,6)
    procedure_labels={}
    specialty_labels={}
    exit_labels={}
    mortality_labels={}
    if view=="detail":
        procedure_option=exact_option("PROC_REA","DBF/TB_SIGTAW.DBF")
        specialty_option=exact_option("ESPEC","CNV/LEITOS.CNV")
        exit_option=exact_option("COBRANCA","CNV/SAIDAPERM.CNV")
        mortality_option=exact_option("MORTE","CNV/MORTES.CNV")
        procedure_labels=_report_relation_index(relation_mapping("SIH",procedure_option),10) if procedure_option else {}
        specialty_labels=relation_mapping("SIH",specialty_option) if specialty_option else {}
        exit_labels=relation_mapping("SIH",exit_option) if exit_option else {}
        mortality_labels=relation_mapping("SIH",mortality_option) if mortality_option else {}
    filters=[]
    if municipality: filters.append(("MUNIC_MOV",municipality))
    filters.extend(selected_filter_codes.items())
    filter_summary=[]
    for spec in PREDEFINED_SIH_FILTER_SPECS:
        names=selected_filter_names.get(spec["key"],[])
        if names:
            value=", ".join(names[:3])+(f" e mais {len(names)-3}" if len(names)>3 else "")
            filter_summary.append({"label":spec["label"],"value":value})
    municipality_name=str(payload.get("municipalityName") or "").strip()[:80] if municipality else "Todos os municípios"
    def city_name(code):
        if not code: return "Município de residência não informado"
        label=_report_label(cnv_label(municipality_mapping,code) or municipality_labels.get(code) or "")
        label=re.sub(rf"^{re.escape(code)}\s*(?:[·–—:-]\s*)?","",label).strip()
        if "IGNORADO" in label.upper() or "EXTERIOR" in label.upper(): return "Ignorado ou exterior"
        if not label or label==code: return f"Município {code}"
        return label
    identity={"report":"sih-rd-admission-flow-v2","source":cache_file_identity(source),"dbf":cache_file_identity(dbf),"definition":cache_file_identity(archive),"view":view,"uf":uf,"municipality":municipality,"filters":selected_filter_codes,"origin":origin_code,"destination":destination_code,"establishment":establishment}
    target=cache_target("predefined-reports",identity)
    cached=cache_read(target)
    if isinstance(cached,dict) and cached.get("ok") is True:
        if progress: progress(98,"Abrindo o fluxo salvo neste computador")
        return cached

    if view=="detail":
        if progress: progress(8,"Localizando as AIHs desta rota")
        detail_names=["CNES","N_AIH","MUNIC_RES","MUNIC_MOV","DT_INTER","DT_SAIDA","PROC_REA","VAL_TOT",*selected_filter_codes]
        for optional_field in ("DIAS_PERM","ESPEC","COBRANCA","MORTE"):
            if optional_field in fieldinfo: detail_names.append(optional_field)
        detail_names=list(dict.fromkeys(detail_names))
        positions={name:index for index,name in enumerate(detail_names)}
        detail_filters=[("MUNIC_RES",origin_code),("MUNIC_MOV",destination_code),("CNES",establishment)]
        detail_filters.extend((field,codes) for field,codes in selected_filter_codes.items())
        unique={}
        processed=[0]
        def detail_progress(done,_total):
            if progress and total_records:
                percent=min(94,10+int(84*done/total_records))
                progress(percent,f"Lendo AIHs da rota · {done:,} de {total_records:,}".replace(",","."))
        for _,record in iter_dbf_fields(dbf,detail_names,with_index=True,pre_filter=detail_filters,processed_counter=processed,scan_callback=detail_progress if progress else None):
            aih=re.sub(r"\D","",str(record[positions["N_AIH"]] or ""))
            cnes=_report_code(record[positions["CNES"]],7)
            if not aih or cnes!=establishment: continue
            key=(cnes,aih)
            if key in unique: continue
            admission_raw=record[positions["DT_INTER"]]
            discharge_raw=record[positions["DT_SAIDA"]]
            admission_date=_sih_calendar_date(admission_raw)
            discharge_date=_sih_calendar_date(discharge_raw)
            admission_label=admission_date.strftime("%d/%m/%Y") if admission_date else ""
            discharge_label=discharge_date.strftime("%d/%m/%Y") if discharge_date else ""
            procedure_code=_report_code(record[positions["PROC_REA"]],10)
            specialty_code=_report_code(record[positions["ESPEC"]],2) if "ESPEC" in positions else ""
            exit_code=str(record[positions["COBRANCA"]] or "").strip() if "COBRANCA" in positions else ""
            death_code=str(record[positions["MORTE"]] or "").strip() if "MORTE" in positions else ""
            unique[key]={
                "aih":aih,"admission":admission_label,"discharge":discharge_label,
                "rawAdmission":admission_date.isoformat() if admission_date else "","rawDischarge":discharge_date.isoformat() if discharge_date else "",
                "procedureCode":procedure_code,
                "procedureName":_report_label(procedure_labels.get(procedure_code) or "Procedimento sem descrição na referência oficial"),
                "specialtyCode":specialty_code,
                "specialty":_report_label(cnv_label(specialty_labels,specialty_code) or "Tipo de leito não informado") if specialty_code else "Tipo de leito não informado",
                "stayDays":_sih_record_number(record,positions,"DIAS_PERM",fieldinfo) if "DIAS_PERM" in positions else None,
                "exitCode":exit_code,
                "exitReason":_report_label(cnv_label(exit_labels,exit_code) or f"Código {exit_code}") if exit_code else "Motivo não informado",
                "deathCode":death_code,
                "deathStatus":_report_label(cnv_label(mortality_labels,death_code) or ("Com óbito" if death_code=="1" else "Sem óbito")) if death_code else "Não informado",
                "totalValue":scaled_text(scaled_integer(record[positions["VAL_TOT"]],int(fieldinfo["VAL_TOT"]["decimals"])),int(fieldinfo["VAL_TOT"]["decimals"])),
            }
        rows=list(unique.values())
        rows.sort(key=lambda row:(row["rawAdmission"],row["aih"]))
        value_decimals=int(fieldinfo["VAL_TOT"]["decimals"])
        value_total=sum(scaled_integer(row["totalValue"],value_decimals) for row in rows)
        stay_total=sum(float(row["stayDays"] or 0) for row in rows if row["stayDays"] is not None)
        exits=sum(1 for row in rows if row["discharge"])
        deaths=sum(1 for row in rows if row["deathCode"]=="1")
        columns=[
            {"id":"aih","label":"AIH","kind":"primary","primaryField":"aih","filterFields":["aih"],"sortField":"aih","type":"text"},
            {"id":"admission","label":"ENTRADA","field":"admission","type":"text","sortField":"rawAdmission"},
            {"id":"discharge","label":"SAÍDA","field":"discharge","type":"text","sortField":"rawDischarge"},
            {"id":"exitReason","label":"MOTIVO DA SAÍDA","field":"exitReason","type":"text","sortField":"exitReason","filterFields":["exitReason","exitCode"]},
            {"id":"procedure","label":"PROCEDIMENTO PRINCIPAL · SIGTAP","kind":"primary","primaryField":"procedureName","secondaryField":"procedureCode","sortField":"procedureName","filterFields":["procedureName","procedureCode"],"type":"text"},
            {"id":"specialty","label":"TIPO DE LEITO","field":"specialty","type":"text","sortField":"specialty","filterFields":["specialty","specialtyCode"]},
            {"id":"stayDays","label":"PERMANÊNCIA (DIAS)","field":"stayDays","type":"number","metricId":"stayDays","decimals":0},
            {"id":"deathStatus","label":"ÓBITO REGISTRADO","field":"deathStatus","type":"text","sortField":"deathStatus"},
            {"id":"totalValue","label":"VALOR DA AIH","field":"totalValue","type":"currency","metricId":"totalValue","decimals":value_decimals},
        ]
        destination_name=city_name(destination_code)
        origin_name=city_name(origin_code)
        hospital_name=_report_label(cnes_labels.get(establishment) or f"CNES {establishment}")
        result={"ok":True,"report":"sih-rd-fluxo","view":"detail","file":source.name,"path":relative,"year":2000+int(filename_match.group("yy")),"month":int(filename_match.group("mm")),"uf":uf,"state":PREDEFINED_UF_NAMES[uf],"municipality":municipality_name,"municipalityCode":municipality or None,"originCode":origin_code,"origin":origin_name,"destinationCode":destination_code,"destination":destination_name,"establishmentCode":establishment,"establishmentName":hospital_name,"detailTitle":f"AIHs · {origin_name} → {destination_name}","detailSubtitle":hospital_name,"filters":filter_summary,"columns":columns,"metrics":[{"id":"stayDays","label":"Permanência (dias)","decimals":0},{"id":"totalValue","label":"Valor total das AIHs","decimals":value_decimals}],"totals":[scaled_text(int(stay_total),0),scaled_text(value_total,value_decimals)],"kpis":[{"label":"AIHs da rota","value":{"value":len(rows)}},{"label":"Saídas registradas","value":{"value":exits}},{"label":"Óbitos registrados","value":{"value":deaths}},{"label":"Permanência acumulada","value":{"value":stay_total,"decimals":0,"suffix":" dias"}}],"records":len(rows),"rows":rows,"notes":[
            "Cada linha representa uma AIH processada no SIH/RD para esta origem, destino e estabelecimento. O número da AIH identifica o registro administrativo; não identifica uma pessoa nesta tela.",
            "A saída e seu motivo vêm dos campos DT_SAIDA e COBRANCA da base. AIHs sem data ou motivo informado permanecem visíveis como não informadas.",
            "O procedimento é o realizado (PROC_REA), descrito pela referência oficial associada ao SIH. A permanência e o valor são os registrados na AIH.",
        ],"cachedAt":time.time()}
        cache_write(target,result,max_bytes=50_000_000,keep=30)
        if progress: progress(97,"Concluindo o detalhamento das AIHs")
        return result

    decimals=int(fieldinfo["VAL_TOT"]["decimals"])
    names=["CNES","N_AIH","MUNIC_RES","MUNIC_MOV","VAL_TOT",*selected_filter_codes]
    names=list(dict.fromkeys(names))
    positions={name:index for index,name in enumerate(names)}
    flow=defaultdict(lambda:{"count":0,"value":0})
    seen_aihs=set()
    processed=[0]
    scope=municipality_name if municipality else PREDEFINED_UF_NAMES[uf]
    def scan_progress(done,_total):
        if progress and total_records:
            percent=min(94,10+int(84*done/total_records))
            progress(percent,f"Lendo AIHs processadas · {done:,} de {total_records:,} · {scope}".replace(",","."))
    for _,record in iter_dbf_fields(dbf,names,with_index=True,pre_filter=filters or None,processed_counter=processed,scan_callback=scan_progress if progress else None):
        cnes=_report_code(record[positions["CNES"]],7)
        aih=re.sub(r"\D","",str(record[positions["N_AIH"]] or ""))
        residence=_report_code(record[positions["MUNIC_RES"]],6)
        destination=_report_code(record[positions["MUNIC_MOV"]],6)
        if not cnes or not aih or not destination or (municipality and destination!=municipality): continue
        unique_key=(cnes,aih)
        if unique_key in seen_aihs: continue
        seen_aihs.add(unique_key)
        key=(residence,destination,cnes)
        row=flow[key]
        row["count"]+=1
        row["value"]+=scaled_integer(record[positions["VAL_TOT"]],decimals)

    uf_by_code={code:state for state,code in PREDEFINED_UF_CODES.items()}
    def flow_type(residence,destination):
        label=city_name(residence).upper()
        if not residence or residence in {"000000","999999"} or "IGNORADO" in label or "EXTERIOR" in label or "NÃO INFORMADO" in label:
            return "Residência ignorada ou exterior",False
        if residence==destination:
            return "Do próprio município",False
        origin_state=uf_by_code.get(residence[:2])
        if residence[:2]==PREDEFINED_UF_CODES[uf]:
            return f"De outro município · {uf}",True
        if origin_state:
            return f"De outro estado · {origin_state}",True
        return "Origem não classificada",False

    total_aihs=sum(item["count"] for item in flow.values())
    total_value=sum(item["value"] for item in flow.values())
    rows=[]
    for (residence,destination,cnes),values in flow.items():
        destination_label=city_name(destination)
        origin_label=city_name(residence)
        category,outside=flow_type(residence,destination)
        share_tenths=(values["count"]*1000+total_aihs//2)//total_aihs if total_aihs else 0
        rows.append({
            "origin":origin_label,"originCode":residence or "","originState":uf_by_code.get(residence[:2],""),"originStateName":PREDEFINED_UF_NAMES.get(uf_by_code.get(residence[:2],""),""),
            "destination":destination_label,"destinationCode":destination,"destinationState":uf_by_code.get(destination[:2],uf),
            "establishment":_report_label(cnes_labels.get(cnes) or f"CNES {cnes}"),"cnes":cnes,
            "flowType":category,"outsideDestination":outside,
            "aihCount":str(values["count"]),"totalValue":scaled_text(values["value"],decimals),
            "share":scaled_text(share_tenths,1),
        })
    rows.sort(key=lambda row:(-int(row["aihCount"]),row["origin"].casefold(),row["destination"].casefold(),row["establishment"].casefold()))
    metrics=[{"id":"aihCount","label":"AIHs processadas","decimals":0},{"id":"totalValue","label":"Valor total AIH","decimals":decimals}]
    columns=[
        {"id":"origin","label":"Município de residência","kind":"primary","primaryField":"origin","secondaryField":"originCode","secondaryPrefix":"Código ","type":"text","sortField":"origin","filterFields":["origin","originCode","originState"]},
        {"id":"originState","label":"UF de residência","field":"originStateName","type":"text","sortField":"originStateName"},
        {"id":"destination","label":"Município da internação","kind":"primary","primaryField":"destination","secondaryField":"destinationCode","type":"text","sortField":"destination","filterFields":["destination","destinationCode","destinationState"]},
        {"id":"establishment","label":"Estabelecimento de destino","kind":"primary","primaryField":"establishment","secondaryField":"cnes","secondaryPrefix":"CNES ","type":"text","sortField":"establishment","filterFields":["establishment","cnes"]},
        {"id":"flowType","label":"Tipo de fluxo","field":"flowType","type":"text","sortField":"flowType"},
        {"id":"aihCount","label":"AIHs","field":"aihCount","type":"number","metricId":"aihCount","decimals":0},
        {"id":"totalValue","label":"Valor total das AIHs","field":"totalValue","type":"currency","metricId":"totalValue","decimals":decimals},
        {"id":"share","label":"Participação","field":"share","type":"percent","decimals":1,"sortField":"share"},
        {"id":"action","label":"Detalhamento","kind":"action","actionType":"flow-detail","actionLabel":"Detalhar →"},
    ]
    result={"ok":True,"report":"sih-rd-fluxo","view":"summary","flatTable":True,"file":source.name,"path":relative,"year":2000+int(filename_match.group("yy")),"month":int(filename_match.group("mm")),"uf":uf,"state":PREDEFINED_UF_NAMES[uf],"municipality":municipality_name,"municipalityCode":municipality or None,"filters":filter_summary,"columns":columns,"metrics":metrics,"totals":[scaled_text(total_aihs,0),scaled_text(total_value,decimals)],"records":total_aihs,"rows":rows,"notes":[
        "Fonte: arquivo SIH/RD e definição oficial do TabWin. MUNIC_RES identifica o município informado como residência; MUNIC_MOV identifica o município de internação; os nomes dos hospitais vêm da relação oficial do CNES usada pelo SIH.",
        "A unidade de contagem é a AIH processada, não a pessoa. Uma pessoa pode ter mais de uma AIH, e internações prolongadas podem aparecer em competências sucessivas.",
        "O código de residência 000000 é descrito pela relação do DATASUS como 'ignorado ou exterior'; a base não permite separar esses dois casos.",
    ],"cachedAt":time.time()}
    cache_write(target,result,max_bytes=50_000_000,keep=30)
    if progress: progress(97,"Concluindo o fluxo de internações")
    return result

def predefined_sih_rd_rejections(payload: dict[str,Any], progress=None):
    """Summarize only RJ rejected AIHs, with optional ER criticality descriptions."""
    if progress: progress(2,"Conferindo as bases hospitalares")
    uf=str(payload.get("uf") or "PA").strip().upper()
    if uf not in PREDEFINED_UF_CODES:
        raise ValueError("Selecione uma unidade da Federação válida.")
    view=str(payload.get("predefinedView") or "summary")
    if view not in {"summary","detail"}:
        raise ValueError("A visualização solicitada não existe.")
    establishment=_report_code(str(payload.get("establishmentCode") or ""),7) if view=="detail" else ""
    if view=="detail" and (not establishment or len(re.sub(r"\D","",str(payload.get("establishmentCode") or "")))>7):
        raise ValueError("Selecione um estabelecimento válido para detalhar.")

    def source_component(path_key,dbf_key,expected_kind,optional=False):
        raw_path=payload.get(path_key)
        if not raw_path:
            if optional: return None
            raise ValueError(f"O arquivo {expected_kind} desta competência não foi informado.")
        source=safe_file(raw_path)
        relative=source.relative_to(UPLOADS).as_posix()
        system,kind,file_match=meta(source)
        if system!="SIH" or kind!=expected_kind:
            raise ValueError(f"Selecione um arquivo SIH/{expected_kind} válido.")
        if file_match.group("uf").upper()!=uf:
            raise ValueError("Os arquivos selecionados precisam pertencer à unidade da Federação escolhida.")
        year=2000+int(file_match.group("yy")); month=int(file_match.group("mm"))
        dbf=safe_dbf(str(payload.get(dbf_key) or converted_relative(relative)),relative)
        return {"source":source,"relative":relative,"dbf":dbf,"match":file_match,"year":year,"month":month,"kind":kind}

    rejected_path_key="rejectedPath" if payload.get("rejectedPath") else "path"
    rejected_dbf_key="rejectedDbfPath" if payload.get("rejectedDbfPath") else "dbfPath"
    rejected=source_component(rejected_path_key,rejected_dbf_key,"RJ")
    errors=source_component("errorPath","errorDbfPath","ER",optional=True)
    year,month=rejected["year"],rejected["month"]
    for component in (errors,):
        if component and (component["year"],component["month"])!=(year,month):
            raise ValueError("Os arquivos precisam ser da mesma competência.")

    municipality=str(payload.get("municipalityCode") or "").strip()
    if municipality and (not municipality.isdigit() or len(municipality)!=6 or municipality[:2]!=PREDEFINED_UF_CODES[uf]):
        raise ValueError("O município selecionado não pertence à unidade da Federação escolhida.")

    _,_,_,rejected_fields=dbf_layout(rejected["dbf"])
    error_fields={}
    if errors:
        _,_,_,error_fields=dbf_layout(errors["dbf"])

    _,definition=archive_def("SIH","RD")
    if definition is None:
        raise RuntimeError("A definição oficial de AIH reduzida não está disponível.")
    definition_options=_report_definition_options(definition)
    def exact_option(field,relation):
        return next((item for item in definition_options if item.get("field")==field and item.get("relation","" ).lower()==relation.lower()),None)
    cnes_option=next((item for item in definition_options if item.get("field")=="CNES" and PurePosixPath(item.get("relation","" )).name.lower()==f"tcnes{uf.lower()}.dbf"),None)
    procedure_option=exact_option("PROC_REA","DBF/TB_SIGTAW.DBF")
    if not cnes_option or not procedure_option:
        raise RuntimeError("A definição oficial não contém as referências de hospitais e procedimentos necessárias ao relatório.")

    selected_filter_codes={}
    selected_filter_names={}
    filter_options={}
    for spec in PREDEFINED_SIH_FILTER_SPECS:
        option=exact_option(spec["field"],spec["relation"])
        mapping=relation_mapping("SIH",option) if option else {}
        filter_options[spec["field"]]=mapping
        raw_values=payload.get(spec["field"]) or []
        if not raw_values: continue
        if not option:
            raise ValueError(f"O filtro {spec['label'].lower()} não existe na definição oficial desta base.")
        codes=_report_expand_filter_values(raw_values,spec,mapping)
        if codes:
            selected_filter_codes[spec["field"]]=codes
            labels=sorted({_report_label(cnv_label(mapping,code)) for code in codes if cnv_label(mapping,code)})
            selected_filter_names[spec["key"]]=labels

    rejected_required=["CNES","N_AIH","PROC_REA","VAL_TOT","VAL_SH","VAL_SP"]
    if municipality:
        rejected_required.append("MUNIC_MOV")
    rejected_required.extend(selected_filter_codes)
    missing_rejected=[field for field in rejected_required if field not in rejected_fields]
    if missing_rejected:
        raise ValueError("Esta competência não contém os campos necessários no SIH/RJ ("+", ".join(missing_rejected)+").")
    if errors and not {"CNES","AIH","CO_ERRO"}.issubset(error_fields):
        errors=None

    if progress: progress(7,"Carregando nomes oficiais de hospitais, procedimentos e críticas")
    cnes_labels=_report_relation_index(relation_mapping("SIH",cnes_option),7)
    procedure_labels=_report_relation_index(relation_mapping("SIH",procedure_option),10)
    error_labels={}
    if errors:
        _,error_definition=archive_def("SIH","ER")
        error_options=_report_definition_options(error_definition) if error_definition else []
        error_option=next((item for item in error_options if item.get("field")=="CO_ERRO" and item.get("relation","" ).lower().endswith("moterro.dbf")),None)
        error_labels=relation_mapping("SIH",error_option) if error_option else {}
        if not error_labels: errors=None
    def hospital_label(code):
        return _report_label(cnes_labels.get(code) or f"CNES {code}")

    sigtap_filter,sigtap_source=_sigtap_procedure_filter(payload,year,month,rejected_fields,"PROC_REA",rejected["dbf"])
    archive=UPLOADS/"DEFINICOES"/"originais"/"TAB_SIH.zip"
    identity={"report":"sih-rj-rejeicoes-v3","sources":[cache_file_identity(item["source"])|{"dbf":cache_file_identity(item["dbf"])} for item in (rejected,*([errors] if errors else []))],"definition":cache_file_identity(archive),"view":view,"establishment":establishment,"uf":uf,"municipality":municipality,"filters":selected_filter_codes,"sigtap":payload.get("sigtapFilters"),"sigtapVersion":sigtap_source.get("sha256") if sigtap_source else None,"sigtapAuditVersion":1}
    target=cache_target("predefined-reports",identity)
    cached=cache_read(target)
    if isinstance(cached,dict) and cached.get("ok") is True:
        if progress: progress(98,"Abrindo o relatório salvo neste computador")
        return cached

    for spec in PREDEFINED_SIH_FILTER_SPECS:
        if spec["key"] in selected_filter_names:
            selected_filter_names[spec["key"]]=[value[:120] for value in selected_filter_names[spec["key"]]]
    def filter_name_summary(names):
        if len(names)<=3: return ", ".join(names)
        return ", ".join(names[:2])+f" e mais {len(names)-2}"
    filter_summary=[{"label":spec["label"],"value":filter_name_summary(selected_filter_names[spec["key"]])} for spec in PREDEFINED_SIH_FILTER_SPECS if spec["key"] in selected_filter_names]
    municipality_name=str(payload.get("municipalityName") or "").strip()[:80] if municipality else "Todos os municípios"
    filters=[]
    if municipality: filters.append(("MUNIC_MOV",municipality))
    filters.extend(selected_filter_codes.items())
    if sigtap_filter: filters.append(sigtap_filter)
    dimension_fields=["COMPLEX","FINANC","FAEC_TP"]
    rejected_names=list(dict.fromkeys(["CNES","N_AIH","PROC_REA",*dimension_fields,"VAL_TOT","VAL_SH","VAL_SP",*selected_filter_codes]))
    rejected_names=[name for name in rejected_names if name in rejected_fields]
    rejected_pos={name:index for index,name in enumerate(rejected_names)}
    rejected_decimals={name:int(rejected_fields[name]["decimals"]) for name in ("VAL_TOT","VAL_SH","VAL_SP")}
    sums=defaultdict(lambda:[0,0,0,0])
    municipality_filter=municipality_name if municipality else PREDEFINED_UF_NAMES[uf]
    selected_names=[name for spec in PREDEFINED_SIH_FILTER_SPECS if spec["key"] in selected_filter_names for name in selected_filter_names[spec["key"]]]
    scope=" · ".join((municipality_filter,*selected_names[:3]))

    def detail_key(record,positions):
        procedure=_report_code(record[positions["PROC_REA"]],10)
        complexity=_report_code(record[positions["COMPLEX"]],2) if "COMPLEX" in positions else ""
        financing=_report_code(record[positions["FINANC"]],2) if "FINANC" in positions else ""
        faec_type=_report_code(record[positions["FAEC_TP"]],6) if "FAEC_TP" in positions else ""
        return (procedure,complexity,financing,faec_type)

    def report_progress(start,end,done,total,stage):
        if progress and total:
            percent=min(end,start+int((end-start)*done/total))
            progress(percent,f"{stage} · {done:,} de {total:,} · {scope}".replace(",","."))

    if progress: progress(12,"Contando AIHs rejeitadas e os valores associados")
    rejected_aihs={}
    seen_rejected=set()
    rejected_processed=[0]
    for _,record in iter_dbf_fields(rejected["dbf"],rejected_names,with_index=True,pre_filter=filters or None,processed_counter=rejected_processed,scan_callback=lambda done,total:report_progress(12,72,done,total,"Lendo AIHs rejeitadas") if progress else None):
        cnes=_report_code(record[rejected_pos["CNES"]],7)
        aih=str(record[rejected_pos["N_AIH"]] or "").strip()
        if not cnes or not aih or (view=="detail" and cnes!=establishment): continue
        rejected_key=(cnes,aih)
        if rejected_key in seen_rejected: continue
        seen_rejected.add(rejected_key)
        group_key=cnes if view=="summary" else detail_key(record,rejected_pos)
        rejected_aihs[rejected_key]=group_key
        values=sums[group_key]
        values[0]+=1
        values[1]+=scaled_integer(record[rejected_pos["VAL_TOT"]],rejected_decimals["VAL_TOT"])
        values[2]+=scaled_integer(record[rejected_pos["VAL_SH"]],rejected_decimals["VAL_SH"])
        values[3]+=scaled_integer(record[rejected_pos["VAL_SP"]],rejected_decimals["VAL_SP"])

    rejection_reason_counts=defaultdict(lambda:defaultdict(set))
    if errors and rejected_aihs and view=="detail":
        if progress: progress(75,"Associando cada AIH às críticas oficiais do processamento")
        error_processed=[0]
        for _,record in iter_dbf_fields(errors["dbf"],["CNES","AIH","CO_ERRO"],with_index=True,processed_counter=error_processed,scan_callback=lambda done,total:report_progress(75,93,done,total,"Lendo motivos da rejeição") if progress else None):
            key=(_report_code(record[0],7),str(record[1] or "").strip())
            group_key=rejected_aihs.get(key)
            code=str(record[2] or "").strip().upper()
            if group_key is None or not code: continue
            rejection_reason_counts[group_key][code].add(key)

    metrics=[
        {"id":"qtd_aih_rejeitada","label":"AIHs rejeitadas","decimals":0},
        {"id":"valor_rejeitado","label":"Valor total associado às AIHs rejeitadas","decimals":rejected_decimals["VAL_TOT"]},
        {"id":"valor_sh_rejeitado","label":"Serviços hospitalares rejeitados","decimals":rejected_decimals["VAL_SH"]},
        {"id":"valor_sp_rejeitado","label":"Serviços profissionais rejeitados","decimals":rejected_decimals["VAL_SP"]},
    ]
    totals=[sum(values[index] for values in sums.values()) for index in range(len(metrics))]
    complexity_labels=filter_options.get("COMPLEX",{})
    financing_labels=filter_options.get("FINANC",{})
    faec_labels=filter_options.get("FAEC_TP",{})
    def reason_items(group_key):
        items=[]
        for code,aih_keys in rejection_reason_counts.get(group_key,{}).items():
            label=_report_label(str(cnv_label(error_labels,code) or "").strip())
            items.append((-len(aih_keys),label.casefold(),code,label,len(aih_keys)))
        items.sort()
        return [f"{code} — {label} ({count:,} AIH{'s' if count!=1 else ''})".replace(",",".") for _,_,code,label,count in items]

    sortable_rows=[]
    for group_key,values in sums.items():
        if view=="summary":
            code=group_key
            label=hospital_label(code)
            dimension_values={}
        else:
            procedure,complexity,financing,faec_type=group_key
            code=procedure
            label=_report_label(procedure_labels.get(code) or "Procedimento principal sem descrição oficial") if code else "Procedimento principal não informado"
            reasons=reason_items(group_key)
            reason_text=" · ".join(reasons) if reasons else "Motivo não disponível no SIH/ER"
            dimension_values={
                "complexity":_report_label(cnv_label(complexity_labels,complexity)) if complexity else "Não informado",
                "financing":_report_label(cnv_label(financing_labels,financing)) if financing else "Não informado",
                "faecType":_report_label(cnv_label(faec_labels,faec_type)) if faec_type else "Não se aplica / não informado",
                "rejectionReason":reason_text,
            }
        row={"code":code,"label":label,"values":[scaled_text(values[index],metric["decimals"]) for index,metric in enumerate(metrics)],"records":values[0],**dimension_values}
        if view=="detail": row["rejectionReasonItems"]=reasons or ["Motivo não disponível no SIH/ER"]
        sortable_rows.append((-values[1],-values[0],label.casefold(),code,tuple(dimension_values.values()),row))
    sortable_rows.sort(key=lambda item:item[:5])
    rows=[item[-1] for item in sortable_rows]
    names=[item["source"].name for item in (rejected,*([errors] if errors else []))]
    result={
        "ok":True,"report":"sih-rj-rejeicoes","view":view,"file":" · ".join(names),"files":names,
        "path":rejected["relative"],"year":year,"month":month,"uf":uf,"state":PREDEFINED_UF_NAMES[uf],
        "municipality":municipality_name,"municipalityCode":municipality or None,"establishmentCode":establishment or None,
        "establishmentName":hospital_label(establishment) if establishment else None,"filters":filter_summary,
        "dimensionLabel":"Estabelecimento hospitalar" if view=="summary" else "Procedimento principal · SIGTAP",
        "detailDimensions":[{"id":"complexity","label":"Complexidade"},{"id":"financing","label":"Financiamento"},{"id":"faecType","label":"Subtipo FAEC"},{"id":"rejectionReason","label":"Motivo da rejeição"}],
        "metrics":metrics,"totals":[scaled_text(value,metric["decimals"]) for value,metric in zip(totals,metrics)],
        "records":sum(values[0] for values in sums.values()),"rows":rows,
        "notes":[
            "Este relatório usa somente o SIH/RJ, arquivo de AIHs rejeitadas. AIHs de continuidade podem aparecer em competências sucessivas; o total mensal não equivale necessariamente a internações únicas.",
            "O SIH/RJ informa os valores associados às próprias AIHs rejeitadas (VAL_TOT, VAL_SH e VAL_SP).",
            "Os motivos vêm dos códigos de crítica do SIH/ER, associados pelo CNES e número da AIH. Uma AIH pode ter mais de um motivo; por isso, a coluna mostra as críticas associadas sem duplicar a contagem ou os valores da AIH.",
            "A quantidade exibida ao lado de cada motivo corresponde a AIHs distintas com aquela crítica; como uma AIH pode ter várias críticas, essas frequências podem se sobrepor.",
            "O filtro de município usa MUNIC_MOV (município da internação), e os filtros adicionais são aplicados às AIHs rejeitadas.",
            *( ["O arquivo ou a referência oficial dos códigos SIH/ER não está disponível para esta competência; os valores de rejeição foram preservados, mas os motivos não puderam ser identificados."] if not errors else [] ),
        ],
    }
    _attach_sigtap_source(result,sigtap_source)
    if progress: progress(97,"Finalizando valores, totais e motivos oficiais")
    cache_write(target,result,max_bytes=100_000_000,keep=30)
    return result

def _read_cnes_establishment_cache(cnes: str, competence: str, allow_stale: bool=False):
    connection=None
    try:
        with CNES_ESTABLISHMENT_CACHE_LOCK:
            CNES_ESTABLISHMENT_CACHE.parent.mkdir(parents=True,exist_ok=True)
            connection=sqlite3.connect(str(CNES_ESTABLISHMENT_CACHE),timeout=8)
            connection.execute("CREATE TABLE IF NOT EXISTS establishment_classifications (cnes TEXT NOT NULL, competence TEXT NOT NULL, data_json TEXT NOT NULL, fetched_at REAL NOT NULL, PRIMARY KEY(cnes,competence))")
            connection.commit()
            row=connection.execute("SELECT data_json,fetched_at FROM establishment_classifications WHERE cnes=? AND competence=?",(cnes,competence)).fetchone()
        if not row: return None
        data=json.loads(row[0])
        if not isinstance(data,dict) or data.get("schemaVersion")!=2: return None
        age=time.time()-float(row[1])
        if age>=7*86400 and not allow_stale: return None
        data["cachedAt"]=float(row[1])
        if age>=7*86400: data["stale"]=True
        return data
    except (OSError,sqlite3.Error,ValueError,TypeError):
        return None
    finally:
        if connection is not None: connection.close()

def _write_cnes_establishment_cache(cnes: str, competence: str, data: dict[str,Any]):
    connection=None
    try:
        with CNES_ESTABLISHMENT_CACHE_LOCK:
            CNES_ESTABLISHMENT_CACHE.parent.mkdir(parents=True,exist_ok=True)
            connection=sqlite3.connect(str(CNES_ESTABLISHMENT_CACHE),timeout=8)
            connection.execute("CREATE TABLE IF NOT EXISTS establishment_classifications (cnes TEXT NOT NULL, competence TEXT NOT NULL, data_json TEXT NOT NULL, fetched_at REAL NOT NULL, PRIMARY KEY(cnes,competence))")
            data["schemaVersion"]=2
            connection.execute("INSERT OR REPLACE INTO establishment_classifications(cnes,competence,data_json,fetched_at) VALUES(?,?,?,?)",(cnes,competence,json.dumps(data,ensure_ascii=True,separators=(",",":")),time.time()))
            connection.commit()
    except (OSError,sqlite3.Error,ValueError,TypeError):
        pass
    finally:
        if connection is not None: connection.close()

def _cnes_open_data_json(path: str, params: dict[str,str] | None = None):
    query=urllib.parse.urlencode(params or {})
    url=f"https://{CNES_OPEN_DATA_HOST}{path}"+(f"?{query}" if query else "")
    request=urllib.request.Request(url,headers={"User-Agent":"SPPtab/1.0","Accept":"application/json"})
    try:
        with open_verified_https(request,CNES_OPEN_DATA_HOST,10) as response:
            raw=response.read(2*1024*1024+1)
            if len(raw)>2*1024*1024: return None,False
    except urllib.error.HTTPError as exc:
        if exc.code==404: return None,True
        return None,False
    except (OSError,TimeoutError,ValueError,urllib.error.URLError):
        return None,False
    try:
        data=json.loads(raw.decode("utf-8"))
        return (data if isinstance(data,dict) else None),True
    except (UnicodeDecodeError,ValueError,TypeError):
        return None,False

def _normalize_cnes_management(value: Any) -> str:
    raw=str(value or "").strip().upper()
    if raw in {"M","MUNICIPAL","MUNICIPAL PLENA","MUNICIPAL PLENO"}: return "MUNICIPAL"
    if raw in {"E","ESTADUAL","ESTADUAL PLENA","ESTADUAL PLENO"}: return "ESTADUAL"
    if raw in {"D","DUPLA","DUPLA GESTAO","GESTAO DUPLA"}: return "DUPLA"
    return "NAO_INFORMADA"

def _normalize_cnes_nature_group(value: Any, nature_code: str="") -> str:
    raw=repair_mojibake_text(str(value or "")).strip().upper()
    normalized=re.sub(r"[^A-Z0-9]+"," ",raw).strip()
    if "PUBLIC" in normalized or "ADMINISTRACAO PUBLICA" in normalized: return "PUBLICO"
    if "SEM FINS" in normalized or "SEM FIM" in normalized: return "SEM_FINS_LUCRATIVOS"
    if "PESSOA FISICA" in normalized or str(nature_code or "").startswith("4"): return "PESSOA_FISICA"
    if any(term in normalized for term in ("PRIVADO","PRIVADA","EMPRESARIAL")): return "PRIVADO"
    if normalized and normalized not in {"NAO INFORMADO","IGNORADO","N A"}: return "OUTROS"
    prefix=str(nature_code or "")[:1]
    return {"1":"PUBLICO","2":"PRIVADO","3":"SEM_FINS_LUCRATIVOS","4":"PESSOA_FISICA"}.get(prefix,"OUTROS" if prefix else "NAO_INFORMADA")

def _cnes_nature_code(value: Any) -> str:
    match=re.search(r"(?<!\d)(\d{4})(?!\d)",str(value or ""))
    return match.group(1) if match else ""

def _normalize_cnes_sus(value: Any) -> str:
    raw=repair_mojibake_text(str(value or "")).strip().upper()
    if raw in {"S","SIM","1","TRUE","YES"}: return "SIM"
    if raw in {"N","NAO","NÃO","0","FALSE","NO"}: return "NAO"
    return "NAO_INFORMADO"

def _cnes_establishment_classification(cnes: str, year: int, month: int, need_sus: bool=False, check_cache: bool=True):
    """Use the CNES open-data API only for facility fields absent from SIH/SP."""
    digits=re.sub(r"\D","",str(cnes or ""))
    if not re.fullmatch(r"\d{7}",digits): return None,False
    competence=f"{year:04d}{month:02d}"
    cached=_read_cnes_establishment_cache(digits,competence) if check_cache else None
    stale=_read_cnes_establishment_cache(digits,competence,allow_stale=True) if check_cache and cached is None else None
    if cached is not None and (not need_sus or cached.get("attendanceChecked")):
        return cached,True

    data=dict(cached or {})
    service_available=False
    if not data.get("competenceChecked"):
        monthly,ok=_cnes_open_data_json("/assistencia-a-saude/cnes-estabelecimentos",{"nu_comp":competence,"co_cnes":digits,"limit":"20","offset":"0"})
        service_available=service_available or ok
        rows=monthly.get("cnes_estabelecimentos",[]) if isinstance(monthly,dict) else []
        row=next((item for item in rows if isinstance(item,dict) and re.sub(r"\D","",str(item.get("co_cnes") or ""))==digits and str(item.get("nu_comp") or "")==competence),None)
        if row:
            nature_code=_cnes_nature_code(row.get("ds_natureza_juridica"))
            data.update({
                "management":_normalize_cnes_management(row.get("tp_gestao")),
                "natureGroup":_normalize_cnes_nature_group(row.get("no_grupo_nat_jur"),nature_code),
                "legalNature":nature_code,
                "source":"competence",
                "sourceCompetence":competence,
            })
        data["competenceChecked"]=bool(ok)

    # Current CNES records cannot silently supply historical classification.
    needs_current=need_sus
    if needs_current and not data.get("currentChecked"):
        current,ok=_cnes_open_data_json(f"/cnes/estabelecimentos/{digits}")
        service_available=service_available or ok
        if isinstance(current,dict) and str(current.get("codigo_cnes") or "").zfill(7)==digits:
            legal_code=_cnes_nature_code(current.get("descricao_natureza_juridica_estabelecimento"))
            data["currentLegalNature"] = legal_code
            if need_sus:
                attendance=current.get("estabelecimento_faz_atendimento_hospitalar_sus")
                if attendance is None: attendance=current.get("estabelecimento_possui_atendimento_hospitalar")
                data["hospitalSUS"]=_normalize_cnes_sus(attendance)
            data["currentUpdatedAt"]=_report_label(current.get("data_atualizacao") or "")[:20]
            if data.get("source")!="competence": data["source"]="current-attendance-only"
        data["currentChecked"]=bool(ok)
        if need_sus: data["attendanceChecked"]=bool(ok)

    if stale and stale.get("source")=="competence" and data.get("source")!="competence":
        return stale,service_available
    if stale and not service_available:
        return stale,False
    if data:
        if not data.get("management"): data["management"]="NAO_INFORMADA"
        if not data.get("natureGroup"): data["natureGroup"]="NAO_INFORMADA"
        if not data.get("legalNature"): data["legalNature"]=""
        if need_sus and not data.get("hospitalSUS"): data["hospitalSUS"]="NAO_INFORMADO"
        _write_cnes_establishment_cache(digits,competence,data)
        return data,service_available
    return None,service_available

def _cnes_establishment_classifications(cnes_codes: list[str], year: int, month: int, need_sus: bool=False, progress=None):
    codes=sorted({re.sub(r"\D","",str(code or "")) for code in cnes_codes if re.fullmatch(r"\d{7}",re.sub(r"\D","",str(code or "")))})
    competence=f"{year:04d}{month:02d}"
    result={}; missing=[]
    for code in codes:
        cached=_read_cnes_establishment_cache(code,competence)
        if cached is not None and (not need_sus or cached.get("attendanceChecked")):
            result[code]=cached
        else: missing.append(code)
    if not missing: return result,0,sum(1 for code in codes if not result.get(code,{}).get("source"))
    failures=0; completed=0
    if progress: progress(80,f"Consultando classificações cadastrais do CNES · {len(missing):,} estabelecimento(s)".replace(",","."))
    with ThreadPoolExecutor(max_workers=16,thread_name_prefix="cnes-estab") as executor:
        futures={executor.submit(_cnes_establishment_classification,code,year,month,need_sus,True):code for code in missing}
        for future in as_completed(futures):
            code=futures[future]
            try:
                data,available=future.result()
                if data is not None: result[code]=data
                if not available and not (data or {}).get("stale"): failures+=1
            except Exception:
                failures+=1
            completed+=1
            if progress and (completed%20==0 or completed==len(missing)):
                progress(min(88,80+int(8*completed/max(1,len(missing)))),f"Lendo o CNES · {completed:,} de {len(missing):,} estabelecimento(s)".replace(",","."))
    return result,failures,sum(1 for code in codes if not result.get(code,{}).get("source"))

CNES_PROFESSIONAL_SERVICE = "https://servicos.saude.gov.br/cnes/ProfissionalSaudeService/v1r0"
CNES_SOAP_NS = "http://www.w3.org/2003/05/soap-envelope"
CNES_PROFESSIONAL_NS = "http://servicos.saude.gov.br/cnes/v1r0/profissionalsaudeservice"
CNES_PROFESSIONAL_FILTER_NS = "http://servicos.saude.gov.br/wsdl/mensageria/v1r0/filtropesquisaprofissionalsaude"
CNES_CNS_NS = "http://servicos.saude.gov.br/schema/cadsus/v5r0/cns"
CNES_WSSE_NS = "http://docs.oasis-open.org/wss/2004/01/oasis-200401-wss-wssecurity-secext-1.0.xsd"
CNES_LOOKUP_CACHE = UPLOADS/".cache"/"cnes-professional-names.sqlite3"
CNES_LOOKUP_CACHE_LOCK = threading.RLock()

def _read_cnes_professional_cache(cns_hash: str):
    connection=None
    try:
        with CNES_LOOKUP_CACHE_LOCK:
            CNES_LOOKUP_CACHE.parent.mkdir(parents=True,exist_ok=True)
            connection=sqlite3.connect(str(CNES_LOOKUP_CACHE),timeout=8)
            connection.execute("CREATE TABLE IF NOT EXISTS professional_names (cns_hash TEXT PRIMARY KEY, name TEXT NOT NULL, cbos_json TEXT NOT NULL, fetched_at REAL NOT NULL)")
            connection.commit()
            row=connection.execute("SELECT name, cbos_json, fetched_at FROM professional_names WHERE cns_hash=?",(cns_hash,)).fetchone()
        if not row or time.time()-float(row[2])>=7*86400: return None
        cbos=json.loads(row[1])
        return {"name":str(row[0] or ""),"cbos":cbos if isinstance(cbos,list) else []}
    except (OSError,sqlite3.Error,ValueError,TypeError):
        return None
    finally:
        if connection is not None: connection.close()

def _write_cnes_professional_cache(cns_hash: str, profile: dict[str,Any]):
    connection=None
    try:
        with CNES_LOOKUP_CACHE_LOCK:
            CNES_LOOKUP_CACHE.parent.mkdir(parents=True,exist_ok=True)
            connection=sqlite3.connect(str(CNES_LOOKUP_CACHE),timeout=8)
            connection.execute("CREATE TABLE IF NOT EXISTS professional_names (cns_hash TEXT PRIMARY KEY, name TEXT NOT NULL, cbos_json TEXT NOT NULL, fetched_at REAL NOT NULL)")
            connection.execute("INSERT OR REPLACE INTO professional_names(cns_hash,name,cbos_json,fetched_at) VALUES(?,?,?,?)",(cns_hash,str(profile.get("name") or ""),json.dumps(profile.get("cbos") or [],ensure_ascii=True,separators=(",",":")),time.time()))
            connection.commit()
    except (OSError,sqlite3.Error,ValueError,TypeError):
        pass
    finally:
        if connection is not None: connection.close()

def _xml_local_name(element):
    return element.tag.rsplit("}",1)[-1] if isinstance(element.tag,str) else ""

def _xml_first_text(element, name):
    for child in element.iter():
        if _xml_local_name(child)==name and (child.text or "").strip():
            return (child.text or "").strip()
    return ""

def cnes_professional_by_cns(cns: str, check_cache: bool = True):
    """Consult the official CNES SOAP service using CNS; keep only name/CBO data."""
    digits=re.sub(r"\D", "", str(cns or ""))
    if not re.fullmatch(r"\d{15}",digits):
        return None,False
    cns_hash=hashlib.sha256(digits.encode("ascii")).hexdigest()
    if check_cache:
        cached=_read_cnes_professional_cache(cns_hash)
        if cached is not None: return cached,True
    envelope=ET.Element(f"{{{CNES_SOAP_NS}}}Envelope")
    header=ET.SubElement(envelope,f"{{{CNES_SOAP_NS}}}Header")
    security=ET.SubElement(header,f"{{{CNES_WSSE_NS}}}Security",{f"{{{CNES_SOAP_NS}}}mustUnderstand":"true"})
    token=ET.SubElement(security,f"{{{CNES_WSSE_NS}}}UsernameToken")
    ET.SubElement(token,f"{{{CNES_WSSE_NS}}}Username").text="CNES.PUBLICO"
    password=ET.SubElement(token,f"{{{CNES_WSSE_NS}}}Password",{"Type":"http://docs.oasis-open.org/wss/2004/01/oasis-200401-wss-username-token-profile-1.0#PasswordText"})
    password.text="cnes#2015public"
    body=ET.SubElement(envelope,f"{{{CNES_SOAP_NS}}}Body")
    request=ET.SubElement(body,f"{{{CNES_PROFESSIONAL_NS}}}requestConsultarProfissionalSaude")
    filters=ET.SubElement(request,f"{{{CNES_PROFESSIONAL_FILTER_NS}}}FiltroPesquisaProfissionalSaude")
    cns_element=ET.SubElement(filters,f"{{{CNES_CNS_NS}}}CNS")
    ET.SubElement(cns_element,f"{{{CNES_CNS_NS}}}numeroCNS").text=digits
    data=ET.tostring(envelope,encoding="utf-8",xml_declaration=True)
    request_obj=urllib.request.Request(
        CNES_PROFESSIONAL_SERVICE,
        data=data,
        headers={"Content-Type":"application/soap+xml; charset=utf-8","Accept":"application/soap+xml, text/xml"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request_obj,timeout=3.5) as response:
            raw=response.read(4*1024*1024+1)
            if len(raw)>4*1024*1024: return None,False
    except urllib.error.HTTPError as exc:
        try: raw=exc.read(4*1024*1024+1)
        except Exception: return None,False
        if len(raw)>4*1024*1024: return None,False
    except (OSError,TimeoutError,urllib.error.URLError):
        return None,False
    try:
        root=ET.fromstring(raw)
    except (ET.ParseError,ValueError):
        return None,False
    if any(_xml_local_name(node)=="Fault" for node in root.iter()):
        return None,False
    returned=[]
    for professional in (node for node in root.iter() if _xml_local_name(node)=="ProfissionalSaude"):
        returned_cns={re.sub(r"\D","",node.text or "") for node in professional.iter() if _xml_local_name(node)=="numeroCNS" and node.text}
        if returned_cns and digits not in returned_cns: continue
        name=_xml_first_text(professional,"Nome")
        cbos=[]
        for cbo in (node for node in professional.iter() if _xml_local_name(node)=="CBO"):
            code=_xml_first_text(cbo,"codigoCBO")
            description=_xml_first_text(cbo,"descricaoCBO")
            if code and re.fullmatch(r"\d{4,6}",re.sub(r"\D","",code)):
                cbos.append({"code":re.sub(r"\D","",code),"label":_report_label(description)[:160]})
        returned.append({"name":_report_label(name)[:255],"cbos":cbos})
    profile=next((item for item in returned if item.get("name")),{"name":"","cbos":[]})
    _write_cnes_professional_cache(cns_hash,profile)
    return profile,True

def _read_cnes_professional_cache_many(cns_hashes: list[str]):
    if not cns_hashes: return {}
    connection=None
    try:
        result={}
        with CNES_LOOKUP_CACHE_LOCK:
            CNES_LOOKUP_CACHE.parent.mkdir(parents=True,exist_ok=True)
            connection=sqlite3.connect(str(CNES_LOOKUP_CACHE),timeout=8)
            connection.execute("CREATE TABLE IF NOT EXISTS professional_names (cns_hash TEXT PRIMARY KEY, name TEXT NOT NULL, cbos_json TEXT NOT NULL, fetched_at REAL NOT NULL)")
            connection.commit()
            for start in range(0,len(cns_hashes),500):
                batch=cns_hashes[start:start+500]
                placeholders=",".join("?" for _ in batch)
                for cns_hash,name,cbos_json,fetched_at in connection.execute(f"SELECT cns_hash,name,cbos_json,fetched_at FROM professional_names WHERE cns_hash IN ({placeholders})",batch):
                    if time.time()-float(fetched_at)>=7*86400: continue
                    try: cbos=json.loads(cbos_json)
                    except (ValueError,TypeError): cbos=[]
                    result[cns_hash]={"name":str(name or ""),"cbos":cbos if isinstance(cbos,list) else []}
        return result
    except (OSError,sqlite3.Error,ValueError,TypeError):
        return {}
    finally:
        if connection is not None: connection.close()

def _report_date(value):
    raw=str(value or "").strip()
    digits=re.sub(r"\D","",raw)
    if len(digits)==8:
        if digits.startswith(("19","20")):
            return f"{digits[6:8]}/{digits[4:6]}/{digits[:4]}"
        return f"{digits[:2]}/{digits[2:4]}/{digits[4:8]}"
    if len(digits)==6 and digits.startswith(("19","20")):
        return f"{digits[4:6]}/{digits[2:4]}/{digits[:4]}"
    return raw[:20]

def predefined_sih_sp_professionals(payload: dict[str,Any], progress=None):
    """Monthly SIH/SP act table, enriched by CNS lookup in the official CNES service."""
    if progress: progress(2,"Conferindo o arquivo de serviços profissionais")
    source=safe_file(payload.get("path",""))
    relative=source.relative_to(UPLOADS).as_posix()
    system,kind,filename_match=meta(source)
    uf=str(payload.get("uf") or "PA").strip().upper()
    if uf not in PREDEFINED_UF_CODES:
        raise ValueError("Selecione uma unidade da Federação válida.")
    if system!="SIH" or kind!="SP" or filename_match.group("uf").upper()!=uf:
        raise ValueError(f"Selecione um arquivo de serviços profissionais (SP) de {uf}.")
    dbf=safe_dbf(str(payload.get("dbfPath") or converted_relative(relative)),relative)
    municipality=str(payload.get("municipalityCode") or "").strip()
    if municipality and (not municipality.isdigit() or len(municipality)!=6 or municipality[:2]!=PREDEFINED_UF_CODES[uf]):
        raise ValueError("O município selecionado não pertence à unidade da Federação escolhida.")

    total_records,_,_,fieldinfo=dbf_layout(dbf)
    _,definition=archive_def("SIH","SP")
    if definition is None:
        raise RuntimeError("A definição oficial dos serviços profissionais (SP) não está disponível.")
    definition_options=_report_definition_options(definition)
    def option_for(field, relation=None, basename=None):
        for item in definition_options:
            if item.get("field")!=field: continue
            if relation is not None and item.get("relation","").replace("\\","/").lower()!=relation.replace("\\","/").lower(): continue
            if basename is not None and PurePosixPath(item.get("relation","").replace("\\","/")).name.lower()!=basename.lower(): continue
            return item
        return None

    aliases={
        "aih":next((name for name in ("SP_NAIH","SP_AIH","N_AIH") if name in fieldinfo),None),
        "cns":next((name for name in ("SP_PF_DOC","SP_PF_CNS","SP_CNS") if name in fieldinfo),None),
        "admission":next((name for name in ("SP_DTINTER","DT_INTER") if name in fieldinfo),None),
        "discharge":next((name for name in ("SP_DTSAIDA","DT_SAIDA") if name in fieldinfo),None),
    }
    required={"CNES":"SP_CNES","procedimento":"SP_ATOPROF","CBO":"SP_PF_CBO","atos":"SP_QTD_ATO","valor":"SP_VALATO","tipo de valor":"IN_TP_VAL"}
    if municipality and "SP_M_HOSP" not in fieldinfo: required["município"]="SP_M_HOSP"
    missing=[label for label,name in required.items() if name not in fieldinfo]
    missing.extend(label for label,name in (("AIH",aliases["aih"]),("CNS do profissional",aliases["cns"])) if not name)
    if missing:
        raise ValueError("Esta competência não contém os campos necessários ao relatório: "+", ".join(missing))
    municipality_field="SP_M_HOSP"
    manager_codes={}
    manager_names={}
    manager_spec=PREDEFINED_SIH_SP_FILTER_SPECS[0]
    manager_option=option_for(manager_spec["field"],manager_spec["relation"])
    manager_mapping=relation_mapping("SIH",manager_option) if manager_option else {}
    raw_manager=payload.get(manager_spec["field"]) or []
    selected_filter_codes={}
    selected_filter_names={}
    if raw_manager:
        if not manager_option: raise ValueError("O filtro de gestor não consta na definição oficial desta base.")
        if manager_spec["field"] not in fieldinfo: raise ValueError("Esta competência não contém o campo de gestor necessário a esse filtro.")
        manager_codes[manager_spec["field"]]=_report_expand_filter_values(raw_manager,manager_spec,manager_mapping)
        manager_names[manager_spec["field"]]=sorted({_report_label(cnv_label(manager_mapping,code)) for code in manager_codes[manager_spec["field"]]})
        selected_filter_codes[manager_spec["field"]]=manager_codes[manager_spec["field"]]
        selected_filter_names[manager_spec["key"]]=manager_names[manager_spec["field"]]

    cbo_spec=PREDEFINED_SIH_SP_FILTER_SPECS[1]
    cbo_option=option_for(cbo_spec["field"],basename="CBO.DBF")
    cbo_mapping=relation_mapping("SIH",cbo_option) if cbo_option else {}
    raw_cbo=payload.get("professionalCboCode") or []
    if raw_cbo:
        if not cbo_option: raise ValueError("O filtro de CBO não consta na definição oficial desta base.")
        if cbo_spec["field"] not in fieldinfo: raise ValueError("Esta competência não contém o campo CBO necessário a esse filtro.")
        cbo_codes=_report_expand_filter_values(raw_cbo,cbo_spec,cbo_mapping)
        selected_filter_codes[cbo_spec["field"]]=cbo_codes
        selected_filter_names[cbo_spec["key"]]=sorted({_report_label(cnv_label(cbo_mapping,code)) for code in cbo_codes})

    _,rd_definition=archive_def("SIH","RD")
    rd_options=_report_definition_options(rd_definition) if rd_definition else []
    legal_nature_option=next((item for item in rd_options if item.get("field")=="NAT_JUR" and item.get("relation","").lower()=="cnv/natjur.cnv"),None)
    cnes_legal_nature_mapping=relation_mapping("SIH",legal_nature_option) if legal_nature_option else {}
    legal_nature_spec=next(spec for spec in PREDEFINED_SIH_FILTER_SPECS if spec["key"]=="legalNature")
    selected_cnes_filters={}
    selected_filter_names={**selected_filter_names}
    cnes_filter_allowed={
        "cnesManagementCode":{
            "MUNICIPAL":"Municipal","ESTADUAL":"Estadual","DUPLA":"Dupla","NAO_INFORMADA":"Não informada no CNES"
        },
        "cnesNatureGroupCode":{
            "PUBLICO":"Público","PRIVADO":"Privado","SEM_FINS_LUCRATIVOS":"Sem fins lucrativos","PESSOA_FISICA":"Pessoa física","OUTROS":"Outros tipos de natureza jurídica","NAO_INFORMADA":"Não informada no CNES"
        },
        "cnesHospitalSUSCode":{
            "SIM":"Sim · possui atendimento hospitalar SUS","NAO":"Não · sem atendimento hospitalar SUS","NAO_INFORMADO":"Sem informação no CNES atual"
        },
    }
    for payload_key,filter_spec in (("cnesManagementCode",PREDEFINED_SIH_SP_CNES_FILTERS[0]),("cnesNatureGroupCode",PREDEFINED_SIH_SP_CNES_FILTERS[1]),("cnesLegalNatureCode",PREDEFINED_SIH_SP_CNES_FILTERS[2]),("cnesHospitalSUSCode",PREDEFINED_SIH_SP_CNES_FILTERS[3])):
        raw_values=payload.get(payload_key) or []
        if isinstance(raw_values,(str,int,float)): raw_values=[raw_values]
        if not isinstance(raw_values,(list,tuple)) or len(raw_values)>500:
            raise ValueError(f"O filtro {filter_spec['label'].lower()} é inválido.")
        if not raw_values: continue
        if payload_key=="cnesLegalNatureCode":
            if not legal_nature_option: raise ValueError("A definição oficial de natureza jurídica do SIH não está disponível.")
            codes=_report_expand_filter_values(raw_values,legal_nature_spec,cnes_legal_nature_mapping)
            labels=sorted({_report_label(cnv_label(cnes_legal_nature_mapping,code)) for code in codes if cnv_label(cnes_legal_nature_mapping,code)})
        else:
            allowed=cnes_filter_allowed[payload_key]
            codes=sorted({str(value or "").strip().upper() for value in raw_values if str(value or "").strip()})
            invalid=[code for code in codes if code not in allowed]
            if invalid: raise ValueError(f"Uma categoria selecionada em {filter_spec['label'].lower()} não é válida.")
            labels=sorted({allowed[code] for code in codes})
        if codes:
            selected_cnes_filters[payload_key]=codes
            selected_filter_codes[payload_key]=codes
            selected_filter_names[filter_spec["key"]]=labels

    value_option=option_for("IN_TP_VAL","CNV/TP_VAL.CNV")
    value_mapping=relation_mapping("SIH",value_option) if value_option else {}
    value_labels=_report_exact_relation_index(value_mapping,1)
    professional_value_codes={code for code,label in value_labels.items() if re.search(r"\bSP\b",str(label),re.I) and not re.search(r"\bSH\b",str(label),re.I)}
    if not professional_value_codes:
        professional_value_codes={"2","4","6"}
    professional_value_codes={_report_code(code,1) for code in professional_value_codes}
    professional_value_codes.discard("")

    filter_summary=[]
    if manager_spec["key"] in selected_filter_names:
        names_for_filter=selected_filter_names[manager_spec["key"]]
        value=", ".join(names_for_filter[:3])+(f" e mais {len(names_for_filter)-3}" if len(names_for_filter)>3 else "")
        filter_summary.append({"label":manager_spec["label"],"value":value,"source":"SIH/SP"})
    names_for_filter=selected_filter_names.get(cbo_spec["key"],[])
    if names_for_filter:
        value=", ".join(names_for_filter[:3])+(f" e mais {len(names_for_filter)-3}" if len(names_for_filter)>3 else "")
        filter_summary.append({"label":cbo_spec["label"],"value":value,"source":"SIH/SP"})
    for filter_spec in PREDEFINED_SIH_SP_CNES_FILTERS:
        names_for_filter=selected_filter_names.get(filter_spec["key"],[])
        if not names_for_filter: continue
        value=", ".join(names_for_filter[:3])+(f" e mais {len(names_for_filter)-3}" if len(names_for_filter)>3 else "")
        source_label="CNES · competência do relatório" if filter_spec["source"]=="competence" else "CNES · cadastro atual"
        filter_summary.append({"label":filter_spec["label"],"value":value,"source":source_label})
    if progress: progress(6,"Carregando nomes oficiais de hospitais, procedimentos e ocupações")
    cnes_option=option_for("SP_CNES",basename=f"TCNES{uf}.DBF") or option_for("SP_CNES",basename="TCNESBR.DBF")
    procedure_option=option_for("SP_ATOPROF",basename="TB_SIGTAW.DBF")
    cbo_option=option_for("SP_PF_CBO",basename="CBO.DBF")
    if not cnes_option or not procedure_option or not cbo_option:
        raise RuntimeError("A definição oficial do SIH/SP não contém as referências necessárias para descrever hospitais, procedimentos e ocupações.")
    cnes_labels=_report_relation_index(relation_mapping("SIH",cnes_option),7)
    procedure_labels=_report_relation_index(relation_mapping("SIH",procedure_option),10)
    cbo_labels=_report_relation_index(relation_mapping("SIH",cbo_option),6)
    manager_labels=_report_relation_index(manager_mapping,manager_spec["width"])

    sigtap_filter,sigtap_source=_sigtap_procedure_filter(payload,2000+int(filename_match.group("yy")),int(filename_match.group("mm")),fieldinfo,"SP_ATOPROF",dbf)
    source_identity=cache_file_identity(source); dbf_identity=cache_file_identity(dbf)
    archive=UPLOADS/"DEFINICOES"/"originais"/"TAB_SIH.zip"
    identity={"report":"sih-sp-profissionais-v7","source":source_identity,"dbf":dbf_identity,"definition":cache_file_identity(archive),"uf":uf,"municipality":municipality,"filters":selected_filter_codes,"sigtap":payload.get("sigtapFilters"),"sigtapVersion":sigtap_source.get("sha256") if sigtap_source else None,"sigtapAuditVersion":1}
    target=cache_target("predefined-reports",identity)
    cached=cache_read(target)
    if isinstance(cached,dict) and cached.get("ok") is True and time.time()-float(cached.get("cachedAt",0) or 0)<7*86400:
        if progress: progress(98,"Abrindo o relatório salvo neste computador")
        return cached

    field_names=[aliases["aih"],aliases["cns"],"SP_CNES","SP_ATOPROF","SP_PF_CBO","SP_QTD_ATO","SP_VALATO","IN_TP_VAL",municipality_field,"SP_GESTOR",aliases["admission"],aliases["discharge"]]
    names=list(dict.fromkeys(name for name in field_names if name and name in fieldinfo))
    positions={name:index for index,name in enumerate(names)}
    decimals={name:int(fieldinfo[name]["decimals"]) for name in names}
    filters=[]
    if municipality: filters.append((municipality_field,municipality))
    if manager_spec["field"] in selected_filter_codes: filters.append((manager_spec["field"],selected_filter_codes[manager_spec["field"]]))
    if cbo_spec["field"] in selected_filter_codes: filters.append((cbo_spec["field"],selected_filter_codes[cbo_spec["field"]]))
    filters.append(("IN_TP_VAL",sorted(professional_value_codes)))
    if sigtap_filter: filters.append(sigtap_filter)
    grouped={}
    cns_frequency=defaultdict(int)
    processed=[0]
    municipality_name=str(payload.get("municipalityName") or "").strip()[:80] if municipality else "Todos os municípios"
    def scan_progress(done,_total):
        if progress and total_records:
            percent=min(78,10+int(68*done/total_records))
            progress(percent,f"Lendo serviços profissionais · {done:,} de {total_records:,} · {municipality_name if municipality else PREDEFINED_UF_NAMES[uf]}".replace(",","."))
    act_decimals=decimals["SP_QTD_ATO"]
    value_decimals=decimals["SP_VALATO"]
    for _,record in iter_dbf_fields(dbf,names,with_index=True,pre_filter=filters or None,processed_counter=processed,scan_callback=scan_progress if progress else None):
        aih=re.sub(r"\D","",str(record[positions[aliases["aih"]]] or ""))
        cns=re.sub(r"\D","",str(record[positions[aliases["cns"]]] or ""))
        cnes=_report_code(record[positions["SP_CNES"]],7)
        procedure=_report_code(record[positions["SP_ATOPROF"]],10)
        cbo=_report_code(record[positions["SP_PF_CBO"]],6)
        if not aih or not cnes: continue
        admission=_report_date(record[positions[aliases["admission"]]]) if aliases["admission"] and aliases["admission"] in positions else ""
        discharge=_report_date(record[positions[aliases["discharge"]]]) if aliases["discharge"] and aliases["discharge"] in positions else ""
        period=" – ".join(value for value in (admission,discharge) if value) or f"Competência {filename_match.group('mm')}/{2000+int(filename_match.group('yy'))}"
        key=(aih,admission,discharge,cnes,procedure,cns,cbo)
        item=grouped.get(key)
        acts=scaled_integer(record[positions["SP_QTD_ATO"]],act_decimals)
        amount=scaled_integer(record[positions["SP_VALATO"]],value_decimals)
        if item is None: grouped[key]=[acts,amount,1]
        else:
            item[0]=max(item[0],acts)
            item[1]+=amount
            item[2]+=1
        if len(cns)==15 and set(cns)!={"0"}: cns_frequency[cns]+=1

    cnes_filter_notes=[]
    if selected_cnes_filters:
        cnes_codes=sorted({key[3] for key in grouped})
        need_sus="cnesHospitalSUSCode" in selected_cnes_filters
        cnes_classifications,cnes_failures,cnes_unclassified=_cnes_establishment_classifications(
            cnes_codes,2000+int(filename_match.group("yy")),int(filename_match.group("mm")),need_sus,
            progress=lambda percent,message: progress(percent,message) if progress else None,
        )
        if cnes_failures:
            raise RuntimeError("Não foi possível consultar o CNES para todos os estabelecimentos. Tente novamente quando a conexão com os serviços públicos estiver estável.")
        if need_sus and any(not data.get("attendanceChecked") for data in cnes_classifications.values()):
            raise RuntimeError("O CNES não confirmou o atendimento hospitalar SUS de todos os estabelecimentos. Tente novamente quando a consulta cadastral estiver disponível.")
        selected_key_to_data={
            "cnesManagementCode":"management",
            "cnesNatureGroupCode":"natureGroup",
            "cnesLegalNatureCode":"legalNature",
            "cnesHospitalSUSCode":"hospitalSUS",
        }
        filtered_grouped={}
        for key,values in grouped.items():
            classification=cnes_classifications.get(key[3],{})
            if not classification.get("source"): continue
            matches=True
            for filter_key,codes in selected_cnes_filters.items():
                if str(classification.get(selected_key_to_data[filter_key]) or "") not in codes:
                    matches=False
                    break
            if matches: filtered_grouped[key]=values
        grouped=filtered_grouped
        source_competence_count=sum(1 for data in cnes_classifications.values() if data.get("source")=="competence")
        source_current_count=sum(1 for data in cnes_classifications.values() if data.get("source")=="current-attendance-only")
        cnes_filter_notes.append("Tipo de gestão e natureza jurídica do CNES usam apenas a competência do relatório. Quando o cadastro histórico não está disponível, esses campos ficam sem classificação.")
        stale_classifications=[data for data in cnes_classifications.values() if data.get("stale")]
        if stale_classifications:
            latest=max(float(data.get("cachedAt") or 0) for data in stale_classifications)
            cnes_filter_notes.append(f"O CNES não respondeu para {len(stale_classifications):,} cadastro(s); usada a última cópia válida da competência {filename_match.group('mm')}/{2000+int(filename_match.group('yy'))}, consultada em {time.strftime('%d/%m/%Y',time.localtime(latest))}.".replace(",","."))
        if need_sus:
            cnes_filter_notes.append("O filtro de atendimento hospitalar SUS consulta a situação atual do CNES e pode diferir da situação do estabelecimento na competência histórica.")
        if source_current_count:
            cnes_filter_notes.append(f"A situação atual de atendimento SUS foi consultada para {source_current_count:,} estabelecimento(s) sem classificação histórica disponível; ela não substitui gestão ou natureza jurídica da competência.".replace(",","."))
        if cnes_unclassified:
            cnes_filter_notes.append(f"{cnes_unclassified:,} estabelecimento(s) não tiveram classificação localizada no CNES e foram excluídos pelo filtro selecionado.".replace(",","."))
        allowed_cns={key[5] for key in grouped if key[5]}
        cns_frequency=defaultdict(int,{cns:count for cns,count in cns_frequency.items() if cns in allowed_cns})

    lookup_candidates=sorted(cns_frequency,key=lambda code:(-cns_frequency[code],code))
    max_lookup=3000
    if len(lookup_candidates)>max_lookup:
        lookup_candidates=lookup_candidates[:max_lookup]
        skipped_lookups=len(cns_frequency)-max_lookup
    else: skipped_lookups=0
    cns_hashes={cns:hashlib.sha256(cns.encode("ascii")).hexdigest() for cns in lookup_candidates}
    cached_by_hash=_read_cnes_professional_cache_many(list(cns_hashes.values()))
    cached_profiles={cns:cached_by_hash[cns_hash] for cns,cns_hash in cns_hashes.items() if cns_hash in cached_by_hash}
    missing_cns=[cns for cns in lookup_candidates if cns not in cached_profiles]

    lookup_error=False
    if missing_cns:
        professional_start=89 if selected_cnes_filters else 80
        if progress: progress(professional_start,f"Consultando o CNS de {len(missing_cns):,} profissional(is) no CNES".replace(",","."))
        first_profile,service_available=cnes_professional_by_cns(missing_cns[0],check_cache=False)
        if service_available:
            if first_profile is not None: cached_profiles[missing_cns[0]]=first_profile
            remaining=missing_cns[1:]
            completed=1
            with ThreadPoolExecutor(max_workers=12,thread_name_prefix="cnes-cns") as executor:
                futures={executor.submit(cnes_professional_by_cns,cns,False):cns for cns in remaining}
                for future in as_completed(futures):
                    cns=futures[future]
                    try:
                        profile,ok=future.result()
                        if ok and profile is not None: cached_profiles[cns]=profile
                        elif not ok: lookup_error=True
                    except Exception:
                        lookup_error=True
                    completed+=1
                    if progress and (completed%25==0 or completed==len(missing_cns)):
                        progress(min(96,professional_start+int((96-professional_start)*completed/max(1,len(missing_cns)))),f"Consultando profissionais no CNES · {completed:,} de {len(missing_cns):,}".replace(",","."))
        else:
            lookup_error=True
            if first_profile is not None: cached_profiles[missing_cns[0]]=first_profile

    rows=[]
    total_acts=0; total_value=0
    for key,values in grouped.items():
        aih,admission,discharge,cnes,procedure,cns,cbo=key
        profile=cached_profiles.get(cns,{})
        professional_name=_report_label(profile.get("name") or "") or ("CNS não informado" if not cns else "Nome não localizado no CNES")
        cnes_cbo=next((item for item in profile.get("cbos",[]) if _report_code(item.get("code"),6)==cbo),None) if cbo else None
        cbo_label=_report_label(cbo_labels.get(cbo) or (cnes_cbo.get("label") if cnes_cbo else "") or "Ocupação não informada")
        cnes_name=_report_label(cnes_labels.get(cnes) or f"CNES {cnes}")
        procedure_name=_report_label(procedure_labels.get(procedure) or "Procedimento sem descrição SIGTAP")
        period=" – ".join(value for value in (_report_date(admission),_report_date(discharge)) if value) or f"Competência {filename_match.group('mm')}/{2000+int(filename_match.group('yy'))}"
        total_acts+=values[0]; total_value+=values[1]
        rows.append({
            "aih":aih,"period":period,"establishment":cnes_name,"cnes":cnes,
            "procedureCode":procedure,"procedureName":procedure_name,
            "cns":cns,"professionalName":professional_name,"cbo":cbo,"cboName":cbo_label,
            "acts":scaled_text(values[0],act_decimals),"value":scaled_text(values[1],value_decimals),
            "records":values[2],
        })
    rows.sort(key=lambda row:(-scaled_integer(row["value"],value_decimals),row["establishment"].casefold(),row["aih"],row["procedureCode"],row["cns"]))
    total_aihs=len({row["aih"] for row in rows})
    notes=[
        "Fonte: arquivo detalhado SIH/SP da competência. Cada linha agrupa o mesmo AIH, período, hospital, procedimento, CNS e CBO.",
        "A consulta considera os componentes de valor profissional identificados na definição oficial do SIH (Valor SP e complementos SP). A quantidade de atos é contada uma vez por combinação para não repetir atos quando a base traz mais de um tipo de valor.",
        "O nome é consultado pelo CNS no serviço oficial do CNES. O cadastro é a situação disponível na consulta atual e pode diferir do vínculo existente na competência histórica; quando não localizado, a tabela mantém o CNS e o CBO do arquivo SIH/SP.",
    ]
    if lookup_error: notes.append("O CNES não respondeu nesta consulta. Os dados de produção foram carregados e os nomes serão consultados novamente quando o serviço estiver disponível.")
    notes.extend(cnes_filter_notes)
    if skipped_lookups: notes.append(f"Por segurança de tempo, o enriquecimento foi limitado aos {max_lookup:,} CNS mais frequentes nesta consulta; os demais continuam identificados pelo CNS.".replace(",","."))
    metrics=[{"id":"acts","label":"Atos","decimals":act_decimals},{"id":"value","label":"Valor do ato","decimals":value_decimals}]
    columns=[
        {"id":"aih","label":"AIH / período","field":"aih","primaryField":"aih","secondaryField":"period","type":"text","sortField":"aih"},
        {"id":"establishment","label":"Estabelecimento","field":"establishment","primaryField":"establishment","secondaryField":"cnes","secondaryPrefix":"CNES ","type":"text","sortField":"establishment"},
        {"id":"procedure","label":"Procedimento do ato","field":"procedureCode","primaryField":"procedureCode","secondaryField":"procedureName","type":"text","sortField":"procedureCode"},
        {"id":"professional","label":"Profissional executor · CNS","field":"professionalName","primaryField":"professionalName","secondaryField":"cns","secondaryPrefix":"CNS ","type":"text","sortField":"professionalName"},
        {"id":"cbo","label":"CBO do profissional","field":"cboName","primaryField":"cboName","secondaryField":"cbo","secondaryPrefix":"CBO ","type":"text","sortField":"cboName"},
        {"id":"acts","label":"Atos","field":"acts","type":"number","metricId":"acts","decimals":act_decimals},
        {"id":"value","label":"Valor do ato","field":"value","type":"currency","metricId":"value","decimals":value_decimals},
    ]
    result={
        "ok":True,"report":"sih-sp-profissionais","view":"summary","flatTable":True,
        "file":source.name,"path":relative,"year":2000+int(filename_match.group("yy")),"month":int(filename_match.group("mm")),
        "uf":uf,"state":PREDEFINED_UF_NAMES[uf],"municipality":municipality_name,"municipalityCode":municipality or None,
        "filters":filter_summary,"columns":columns,"metrics":metrics,
        "totals":[scaled_text(total_acts,act_decimals),scaled_text(total_value,value_decimals)],
        "records":sum(row["records"] for row in rows),"totalAIHs":total_aihs,"rows":rows,
        "notes":notes,"cachedAt":time.time(),"professionalLookups":len(cached_profiles),"professionalLookupCandidates":len(cns_frequency),
    }
    _attach_sigtap_source(result,sigtap_source)
    if progress: progress(97,"Finalizando a tabela de produção profissional")
    if not lookup_error: cache_write(target,result,max_bytes=100_000_000,keep=30)
    return result

CNES_LEITO_SERVICE = "https://servicos.saude.gov.br/cnes/LeitoService/v1r0"
CNES_LEITO_NS = "http://servicos.saude.gov.br/cnes/v1r0/leitoservice"
CNES_LEITO_DATA_NS = "http://servicos.saude.gov.br/schema/cnes/v1r0/leito"
CNES_CODE_NS = "http://servicos.saude.gov.br/schema/cnes/v1r0/codigocnes"
CNES_BED_CACHE = UPLOADS/".cache"/"cnes-bed-counts.sqlite3"
CNES_BED_CACHE_LOCK = threading.RLock()

def _read_cnes_bed_cache(cnes: str, allow_stale: bool=False):
    connection=None
    try:
        with CNES_BED_CACHE_LOCK:
            CNES_BED_CACHE.parent.mkdir(parents=True,exist_ok=True)
            connection=sqlite3.connect(str(CNES_BED_CACHE),timeout=8)
            connection.execute("CREATE TABLE IF NOT EXISTS bed_counts (cnes TEXT PRIMARY KEY, data_json TEXT NOT NULL, fetched_at REAL NOT NULL)")
            connection.commit()
            row=connection.execute("SELECT data_json,fetched_at FROM bed_counts WHERE cnes=?",(cnes,)).fetchone()
        if not row: return None
        data=json.loads(row[0])
        if not isinstance(data,dict): return None
        age=time.time()-float(row[1])
        if age>=7*86400 and not allow_stale: return None
        data["cachedAt"]=float(row[1])
        if age>=7*86400: data["stale"]=True
        return data
    except (OSError,sqlite3.Error,ValueError,TypeError):
        return None
    finally:
        if connection is not None: connection.close()

def _write_cnes_bed_cache(cnes: str, data: dict[str,Any]):
    connection=None
    try:
        with CNES_BED_CACHE_LOCK:
            CNES_BED_CACHE.parent.mkdir(parents=True,exist_ok=True)
            connection=sqlite3.connect(str(CNES_BED_CACHE),timeout=8)
            connection.execute("CREATE TABLE IF NOT EXISTS bed_counts (cnes TEXT PRIMARY KEY, data_json TEXT NOT NULL, fetched_at REAL NOT NULL)")
            connection.execute("INSERT OR REPLACE INTO bed_counts(cnes,data_json,fetched_at) VALUES(?,?,?)",(cnes,json.dumps(data,ensure_ascii=True,separators=(",",":")),time.time()))
            connection.commit()
    except (OSError,sqlite3.Error,ValueError,TypeError):
        pass
    finally:
        if connection is not None: connection.close()

def cnes_bed_counts_by_code(cnes: str, check_cache: bool=True):
    """Read SUS bed totals from the official CNES service and cache the public response."""
    digits=re.sub(r"\D","",str(cnes or ""))
    if not re.fullmatch(r"\d{7}",digits): return None,False
    if check_cache:
        cached=_read_cnes_bed_cache(digits)
        if cached is not None: return cached,True
    envelope=ET.Element(f"{{{CNES_SOAP_NS}}}Envelope")
    header=ET.SubElement(envelope,f"{{{CNES_SOAP_NS}}}Header")
    security=ET.SubElement(header,f"{{{CNES_WSSE_NS}}}Security",{f"{{{CNES_SOAP_NS}}}mustUnderstand":"true"})
    token=ET.SubElement(security,f"{{{CNES_WSSE_NS}}}UsernameToken")
    ET.SubElement(token,f"{{{CNES_WSSE_NS}}}Username").text="CNES.PUBLICO"
    password=ET.SubElement(token,f"{{{CNES_WSSE_NS}}}Password",{"Type":"http://docs.oasis-open.org/wss/2004/01/oasis-200401-wss-username-token-profile-1.0#PasswordText"})
    password.text="cnes#2015public"
    body=ET.SubElement(envelope,f"{{{CNES_SOAP_NS}}}Body")
    request=ET.SubElement(body,f"{{{CNES_LEITO_NS}}}requestConsultarLeitosCNES")
    code=ET.SubElement(request,f"{{{CNES_CODE_NS}}}CodigoCNES")
    ET.SubElement(code,f"{{{CNES_CODE_NS}}}codigo").text=digits
    request_obj=urllib.request.Request(
        CNES_LEITO_SERVICE,
        data=ET.tostring(envelope,encoding="utf-8",xml_declaration=True),
        headers={"Content-Type":"application/soap+xml; charset=utf-8","Accept":"application/soap+xml, text/xml"},
        method="POST",
    )
    try:
        with open_verified_https(request_obj,"servicos.saude.gov.br",7) as response:
            raw=response.read(4*1024*1024+1)
            if len(raw)>4*1024*1024: return None,False
    except (OSError,TimeoutError,ValueError,urllib.error.URLError):
        return None,False
    try:
        root=ET.fromstring(raw)
    except (ET.ParseError,ValueError):
        return None,False
    if any(_xml_local_name(node)=="Fault" for node in root.iter()): return None,False
    categories=[]
    updated=[]
    beds_sus=0
    uti_beds=0
    for item in (node for node in root.iter() if _xml_local_name(node)=="leito"):
        description=_report_label(_xml_first_text(item,"descricao"))[:160]
        raw_sus=_xml_first_text(item,"quantidadeLeitoSUS")
        try: amount=max(0,int(Decimal(raw_sus or "0")))
        except (InvalidOperation,ValueError,TypeError): amount=0
        if not description: continue
        beds_sus+=amount
        if "UTI" in description.upper(): uti_beds+=amount
        updated_value=_xml_first_text(item,"dataAtualizacao")
        if updated_value: updated.append(updated_value[:10])
        categories.append({"label":description,"bedsSus":amount})
    data={"bedsSus":beds_sus,"utiBeds":uti_beds,"updatedAt":max(updated) if updated else "","categories":categories}
    _write_cnes_bed_cache(digits,data)
    return data,True

def _sih_calendar_date(value):
    digits=re.sub(r"\D","",str(value or ""))
    try:
        if len(digits)==8 and digits.startswith(("19","20")):
            return date(int(digits[:4]),int(digits[4:6]),int(digits[6:8]))
        if len(digits)==8:
            return date(int(digits[4:8]),int(digits[2:4]),int(digits[:2]))
    except (ValueError,OverflowError):
        return None
    return None

def _sih_days_in_month(admission, discharge, year: int, month: int, fallback=0):
    first=date(year,month,1)
    next_month=date(year+1,1,1) if month==12 else date(year,month+1,1)
    start=_sih_calendar_date(admission)
    end=_sih_calendar_date(discharge)
    try: fallback_days=max(0,int(Decimal(str(fallback or 0))))
    except (InvalidOperation,ValueError,TypeError): fallback_days=0
    if start and end and end>=start:
        span=max(0,(min(end,next_month)-max(start,first)).days)
        if span==0 and start==end and first<=start<next_month:
            return min(1,max(1,fallback_days))
        return span
    return fallback_days

def _sih_record_number(record, positions, field, fieldinfo, default=0):
    if field not in positions: return default
    try:
        decimals=int(fieldinfo[field]["decimals"])
        raw=scaled_integer(record[positions[field]],decimals)
        return float(Decimal(raw).scaleb(-decimals))
    except (InvalidOperation,ValueError,TypeError,IndexError):
        return default

def _sih_bed_component(payload, path_key, dbf_key, expected_kind, uf, optional=False):
    raw_path=payload.get(path_key)
    if not raw_path:
        if optional: return None
        raise ValueError(f"O arquivo SIH/{expected_kind} desta competência não foi informado.")
    source=safe_file(raw_path)
    relative=source.relative_to(UPLOADS).as_posix()
    system,kind,match=meta(source)
    if system!="SIH" or kind!=expected_kind or match.group("uf").upper()!=uf:
        raise ValueError(f"Selecione um arquivo SIH/{expected_kind} válido para {uf}.")
    dbf=safe_dbf(str(payload.get(dbf_key) or converted_relative(relative)),relative)
    return {"source":source,"relative":relative,"dbf":dbf,"match":match,"kind":kind,"year":2000+int(match.group("yy")),"month":int(match.group("mm"))}

def predefined_sih_bed_occupancy(payload: dict[str,Any], progress=None):
    """Summarize monthly AIH bed-days, CNES SUS capacity and related SP services."""
    view=str(payload.get("predefinedView") or "summary")
    if view not in {"summary","detail","services"}:
        raise ValueError("A visualização solicitada não existe.")
    uf=str(payload.get("uf") or "PA").strip().upper()
    if uf not in PREDEFINED_UF_CODES:
        raise ValueError("Selecione uma unidade da Federação válida.")
    if progress: progress(2,"Conferindo as AIHs processadas e rejeitadas")

    if view=="services":
        return _predefined_sih_occupancy_services(payload,uf,progress)

    establishment=_report_code(str(payload.get("establishmentCode") or ""),7) if view=="detail" else ""
    if view=="detail" and (not establishment or len(re.sub(r"\D","",str(payload.get("establishmentCode") or "")))>7):
        raise ValueError("Selecione um estabelecimento válido para detalhar.")
    rd=_sih_bed_component(payload,"path","dbfPath","RD",uf)
    rj=_sih_bed_component(payload,"rejectedPath","rejectedDbfPath","RJ",uf)
    er=_sih_bed_component(payload,"errorPath","errorDbfPath","ER",uf,optional=True) if view=="detail" else None
    year,month=rd["year"],rd["month"]
    for item in (rj,er):
        if item and (item["year"],item["month"])!=(year,month):
            raise ValueError("RD, RJ e ER precisam pertencer à mesma competência.")
    _,_,_,rd_fields=dbf_layout(rd["dbf"])
    _,_,_,rj_fields=dbf_layout(rj["dbf"])
    er_fields=dbf_layout(er["dbf"])[3] if er else {}
    municipality=str(payload.get("municipalityCode") or "").strip()
    if municipality and (not municipality.isdigit() or len(municipality)!=6 or municipality[:2]!=PREDEFINED_UF_CODES[uf]):
        raise ValueError("O município selecionado não pertence à unidade da Federação escolhida.")

    _,definition=archive_def("SIH","RD")
    if definition is None: raise RuntimeError("A definição oficial de AIH reduzida não está disponível.")
    options=_report_definition_options(definition)
    def exact_option(field,relation):
        return next((item for item in options if item.get("field")==field and item.get("relation","").lower()==relation.lower()),None)
    selected_codes={}
    selected_names={}
    filter_mappings={}
    for spec in PREDEFINED_SIH_OCCUPANCY_FILTER_SPECS:
        option=exact_option(spec["field"],spec["relation"])
        mapping=relation_mapping("SIH",option) if option else {}
        filter_mappings[spec["field"]]=mapping
        raw_values=payload.get(spec["field"]) or []
        if raw_values:
            if not option: raise ValueError(f"O filtro {spec['label'].lower()} não existe na definição oficial.")
            codes=_report_expand_filter_values(raw_values,spec,mapping)
            if codes:
                selected_codes[spec["field"]]=codes
                selected_names[spec["key"]]=sorted({_report_label(cnv_label(mapping,code)) for code in codes if cnv_label(mapping,code)})

    required_common={"CNES","N_AIH","PROC_REA","ESPEC","DT_INTER","DT_SAIDA"}
    optional_common={"QT_DIARIAS","DIAS_PERM","UTI_MES_TO","UTI_INT_TO","COBRANCA"}
    for label,fields in (("SIH/RD",rd_fields),("SIH/RJ",rj_fields)):
        missing=sorted(required_common-fields.keys())
        if missing: raise ValueError(f"A base {label} não contém campos necessários: {', '.join(missing)}.")
        if municipality and "MUNIC_MOV" not in fields: raise ValueError(f"A base {label} não permite filtrar o município da internação.")
        missing_filters=[name for name in selected_codes if name not in fields]
        if missing_filters: raise ValueError(f"A base {label} não contém campos de filtro: {', '.join(missing_filters)}.")

    relation_options={
        "cnes":next((item for item in options if item.get("field")=="CNES" and PurePosixPath(item.get("relation","").replace("\\","/")).name.lower()==f"tcnes{uf.lower()}.dbf"),None),
        "procedure":exact_option("PROC_REA","DBF/TB_SIGTAW.DBF"),
        "specialty":exact_option("ESPEC","CNV/LEITOS.CNV"),
        "exit":exact_option("COBRANCA","CNV/SAIDAPERM.CNV"),
    }
    if not relation_options["cnes"] or not relation_options["procedure"] or not relation_options["specialty"]:
        raise RuntimeError("A definição oficial do SIH não contém as referências de estabelecimentos, procedimentos e leitos necessárias.")
    cnes_labels=_report_relation_index(relation_mapping("SIH",relation_options["cnes"]),7)
    procedure_labels=_report_relation_index(relation_mapping("SIH",relation_options["procedure"]),10)
    specialty_labels=relation_mapping("SIH",relation_options["specialty"])
    exit_labels=relation_mapping("SIH",relation_options["exit"]) if relation_options["exit"] else {}
    error_labels={}
    if er:
        if not {"CNES","AIH","CO_ERRO"}.issubset(er_fields): er=None
        else:
            _,error_definition=archive_def("SIH","ER")
            error_options=_report_definition_options(error_definition) if error_definition else []
            error_option=next((item for item in error_options if item.get("field")=="CO_ERRO" and item.get("relation","").replace("\\","/").lower().endswith("moterro.dbf")),None)
            error_labels=relation_mapping("SIH",error_option) if error_option else {}
            if not error_labels: er=None

    sigtap_filter,sigtap_source=_sigtap_procedure_filter(payload,year,month,rd_fields,"PROC_REA",rd["dbf"])
    if sigtap_source and "PROC_REA" in rj_fields:
        sigtap_source={**sigtap_source,"unmatchedOther":_sigtap_unmatched_codes(rj["dbf"],"PROC_REA",f"{year:04d}{month:02d}",sigtap_source["sha256"]),"unmatchedOtherSource":rj["dbf"].name}
    source_items=[rd,rj,*([er] if er else [])]
    archive=UPLOADS/"DEFINICOES"/"originais"/"TAB_SIH.zip"
    identity={"report":"sih-bed-occupancy-v3","sources":[cache_file_identity(item["source"])|{"dbf":cache_file_identity(item["dbf"])} for item in source_items],"definition":cache_file_identity(archive),"view":view,"establishment":establishment,"uf":uf,"municipality":municipality,"filters":selected_codes,"sigtap":payload.get("sigtapFilters"),"sigtapVersion":sigtap_source.get("sha256") if sigtap_source else None,"sigtapAuditVersion":1}
    target=cache_target("predefined-reports",identity)
    cached=cache_read(target)
    if isinstance(cached,dict) and cached.get("ok") is True and time.time()-float(cached.get("cachedAt",0) or 0)<7*86400:
        if progress: progress(98,"Abrindo o relatório salvo neste computador")
        return cached

    month_days=calendar.monthrange(year,month)[1]
    municipality_name=str(payload.get("municipalityName") or "").strip()[:80] if municipality else "Todos os municípios"
    filter_summary=[]
    for spec in PREDEFINED_SIH_OCCUPANCY_FILTER_SPECS:
        names=selected_names.get(spec["key"],[])
        if names: filter_summary.append({"label":spec["label"],"value":", ".join(names[:3])+(f" e mais {len(names)-3}" if len(names)>3 else "")})
    base_filters=[]
    if municipality: base_filters.append(("MUNIC_MOV",municipality))
    base_filters.extend(selected_codes.items())

    def scan_ais(component,fields,tag,start_pct,end_pct,day_bucket,want_detail=False):
        fields_to_read=["CNES","N_AIH","PROC_REA","ESPEC","DT_INTER","DT_SAIDA",*optional_common,*selected_codes]
        names=list(dict.fromkeys(name for name in fields_to_read if name in fields))
        positions={name:index for index,name in enumerate(names)}
        decimals={name:int(fields[name]["decimals"]) for name in names}
        required_filter=[]
        for name,value in base_filters:
            if name not in fields: raise ValueError(f"O campo {name} não existe na base {component['kind']}.")
            required_filter.append((name,value))
        if sigtap_filter: required_filter.append(sigtap_filter)
        count=dbf_layout(component["dbf"])[0]
        processed=[0]
        unique={}
        def scan_progress(done,total):
            if progress and count:
                pct=min(end_pct,start_pct+int((end_pct-start_pct)*done/count))
                progress(pct,f"Lendo AIHs {tag} · {done:,} de {count:,} · {municipality_name if municipality else PREDEFINED_UF_NAMES[uf]}".replace(",","."))
        for _,record in iter_dbf_fields(component["dbf"],names,with_index=True,pre_filter=required_filter or None,processed_counter=processed,scan_callback=scan_progress if progress else None):
            cnes=_report_code(record[positions["CNES"]],7)
            aih=re.sub(r"\D","",str(record[positions["N_AIH"]] or ""))
            if not cnes or not aih or (view=="detail" and cnes!=establishment): continue
            key=(cnes,aih)
            if key in unique: continue
            admission_raw=record[positions["DT_INTER"]]
            discharge_raw=record[positions["DT_SAIDA"]]
            fallback=_sih_record_number(record,positions,"QT_DIARIAS",fields) or _sih_record_number(record,positions,"DIAS_PERM",fields)
            stay_days=_sih_days_in_month(admission_raw,discharge_raw,year,month,fallback)
            permanence_days=_sih_record_number(record,positions,"DIAS_PERM",fields) or stay_days
            procedure=_report_code(record[positions["PROC_REA"]],10)
            # ESPEC is stored as a one-digit numeric field in some SIH DBFs,
            # but the official LEITOS.CNV relation uses two-digit codes (02,
            # 03, ...). Pad before looking up the official description.
            specialty=_report_code(record[positions["ESPEC"]],2)
            uti_days=_sih_record_number(record,positions,"UTI_MES_TO",fields)
            uci_days=_sih_record_number(record,positions,"UTI_INT_TO",fields)
            exit_code=str(record[positions["COBRANCA"]] or "").strip() if "COBRANCA" in positions else ""
            item={"cnes":cnes,"aih":aih,"procedureCode":procedure,
                  "procedureName":_report_label(procedure_labels.get(procedure) or "Procedimento sem descrição SIGTAP"),
                  "specialtyCode":specialty,"specialty":_report_label(cnv_label(specialty_labels,specialty) or "Especialidade não informada"),
                  "admission":_report_date(admission_raw),"discharge":_report_date(discharge_raw),
                  "stayDays":stay_days,"dailyCount":stay_days,"permanenceDays":permanence_days,"utiDays":uti_days,"uciDays":uci_days,
                  "exitCode":exit_code,"occurrence":_report_label(cnv_label(exit_labels,exit_code) or "") if exit_code else "",
                  "rawAdmission":str(admission_raw or ""),"rawDischarge":str(discharge_raw or "")}
            unique[key]=item
            totals=day_bucket[cnes]
            totals["days"]+=stay_days
            totals["utiDays"]+=uti_days
            totals["uciDays"]+=uci_days
            totals["aihSet"].add(aih)
            totals["specialties"][specialty]+=stay_days
            if want_detail: totals["details"].append(item)
        return unique

    if progress: progress(9,"Calculando diárias e internações por estabelecimento")
    accepted=defaultdict(lambda:{"days":0,"utiDays":0,"uciDays":0,"aihSet":set(),"specialties":defaultdict(float),"details":[]})
    rejected=defaultdict(lambda:{"days":0,"utiDays":0,"uciDays":0,"aihSet":set(),"specialties":defaultdict(float),"details":[]})
    accepted_items=scan_ais(rd,rd_fields,"processadas",10,52,accepted,view=="detail")
    rejected_items=scan_ais(rj,rj_fields,"rejeitadas",53,72,rejected,view=="detail")
    errors_by_aih=defaultdict(set)
    if er and view=="detail" and rejected_items:
        if progress: progress(75,"Associando críticas de processamento às AIHs rejeitadas")
        error_count=dbf_layout(er["dbf"])[0]
        error_processed=[0]
        def error_progress(done,total):
            if progress and error_count:
                progress(min(85,75+int(10*done/error_count)),f"Lendo ocorrências · {done:,} de {error_count:,}".replace(",","."))
        for _,record in iter_dbf_fields(er["dbf"],["CNES","AIH","CO_ERRO"],with_index=True,processed_counter=error_processed,scan_callback=error_progress if progress else None):
            key=(_report_code(record[0],7),re.sub(r"\D","",str(record[1] or "")))
            if key in rejected_items:
                code=str(record[2] or "").strip().upper()
                if code: errors_by_aih[key].add(code)

    codes=sorted(set(accepted)|set(rejected))
    beds_by_cnes={}
    lookup_errors=0
    missing_beds=[]
    if view=="summary":
        for code in codes:
            cached_beds=_read_cnes_bed_cache(code)
            if cached_beds is not None: beds_by_cnes[code]=cached_beds
            else: missing_beds.append(code)
    if missing_beds:
        if progress: progress(86,f"Consultando a quantidade de leitos SUS no CNES · 0 de {len(missing_beds)}")
        completed=0
        with ThreadPoolExecutor(max_workers=min(12,max(1,len(missing_beds))),thread_name_prefix="cnes-leitos") as executor:
            futures={executor.submit(cnes_bed_counts_by_code,code,False):code for code in missing_beds}
            for future in as_completed(futures):
                code=futures[future]
                try:
                    value,ok=future.result()
                    if ok and value is not None: beds_by_cnes[code]=value
                    else:
                        stale=_read_cnes_bed_cache(code,allow_stale=True)
                        if stale is not None: beds_by_cnes[code]=stale
                        else: lookup_errors+=1
                except Exception:
                    stale=_read_cnes_bed_cache(code,allow_stale=True)
                    if stale is not None: beds_by_cnes[code]=stale
                    else: lookup_errors+=1
                completed+=1
                if progress and (completed%5==0 or completed==len(missing_beds)):
                    progress(min(96,86+int(10*completed/max(1,len(missing_beds)))),f"Consultando leitos SUS no CNES · {completed} de {len(missing_beds)}")

    details_by_cnes=defaultdict(list)
    if view=="detail":
        for key,item in accepted_items.items():
            item["status"]="Processada"
            item["rejectionReasonItems"]=[]
            item["occurrence"]=item.get("occurrence") or "—"
            item["rejectionReason"]=item["occurrence"]
            details_by_cnes[key[0]].append(item)
        for key,item in rejected_items.items():
            codes_for_ai=sorted(errors_by_aih.get(key,set()))
            reasons=[f"{code} — {_report_label(cnv_label(error_labels,code) or 'Crítica sem descrição oficial')}" for code in codes_for_ai]
            item["status"]="Rejeitada"
            item["rejectionReasonItems"]=reasons or ["Motivo não disponível no SIH/ER"]
            item["occurrence"]="; ".join(reasons) if reasons else "Motivo não disponível no SIH/ER"
            item["rejectionReason"]=item["occurrence"]
            details_by_cnes[key[0]].append(item)

    def hospital_label(code): return _report_label(cnes_labels.get(code) or f"CNES {code}")
    rows=[]
    if view=="summary":
        for code in codes:
            actual=accepted[code]
            denied=rejected[code]
            beds=beds_by_cnes.get(code)
            beds_value=int(beds.get("bedsSus",0)) if beds else None
            uti_value=int(beds.get("utiBeds",0)) if beds else None
            avg=actual["days"]/month_days
            occupancy=avg/beds_value*100 if beds_value is not None and beds_value>0 else None
            potential_balance=beds_value-(actual["days"]+denied["days"])/month_days if beds_value is not None else None
            aih_count=len(actual["aihSet"])
            rejected_count=len(denied["aihSet"])
            rejection_rate=rejected_count/(aih_count+rejected_count)*100 if aih_count+rejected_count else 0
            specialty_code=max(actual["specialties"],key=actual["specialties"].get,default="")
            specialty_name=_report_label(cnv_label(specialty_labels,specialty_code) or "Não informada") if specialty_code else "Não informada"
            if beds is None: status="Leitos não informados no CNES"
            elif beds_value==0: status="Sem leitos SUS cadastrados"
            elif occupancy is None: status="Ocupação não calculável"
            elif occupancy>100: status="Acima da capacidade SUS"
            elif occupancy>=85: status="Alta ocupação registrada"
            elif occupancy>=60: status="Ocupação intermediária"
            else: status="Ocupação registrada menor"
            rows.append({"code":code,"label":hospital_label(code),"bedsSus":beds_value,"utiBeds":uti_value,
                "aihCount":aih_count,"dailyCount":actual["days"],"averageDaily":round(avg,1),"occupancyRate":round(occupancy,1) if occupancy is not None else None,
                "mainSpecialty":specialty_name,"mainSpecialtyDays":actual["specialties"].get(specialty_code,0),
                "potentialBalance":round(potential_balance,1) if potential_balance is not None else None,"status":status,
                "rejectionRate":round(rejection_rate,1),"rejectedCount":rejected_count,"rejectedDays":denied["days"]})
        rows.sort(key=lambda row:(-(row["occupancyRate"] if row["occupancyRate"] is not None else -1),-row["dailyCount"],row["label"].casefold(),row["code"]))
        known_bed_rows=[row for row in rows if row["bedsSus"] is not None]
        total_beds=sum(row["bedsSus"] or 0 for row in known_bed_rows)
        total_actual=sum(row["dailyCount"] for row in rows)
        total_rejected=sum(row["rejectedCount"] for row in rows)
        total_aih=sum(row["aihCount"] for row in rows)
        known_actual=sum(row["dailyCount"] for row in known_bed_rows)
        overall_occupancy=known_actual/month_days/total_beds*100 if total_beds and len(known_bed_rows)==len(rows) else None
        occupancy_kpi={"value":round(overall_occupancy,1),"decimals":1,"suffix":"%"} if overall_occupancy is not None else {"text":"—"}
        kpis=[{"label":"Estabelecimentos", "value":{"value":len(rows)}},{"label":"AIHs processadas", "value":{"value":total_aih}},{"label":"Diárias SIH", "value":{"value":total_actual}},{"label":"Ocupação média", "value":occupancy_kpi}]
        columns=[
            {"id":"provider","label":"Prestador","kind":"primary","field":"label","primaryField":"label","secondaryField":"code","secondaryPrefix":"CNES ","filterFields":["label","code"],"sortField":"label","type":"text"},
            {"id":"beds","label":"Leitos SUS","field":"bedsSus","filterFields":["bedsSus","utiBeds"],"type":"number","decimals":0,"totalField":"bedsSus","secondaryField":"utiBeds","secondaryPrefix":"UTI "},
            {"id":"aihs","label":"AIHs","field":"aihCount","type":"number","decimals":0,"totalField":"aihCount"},
            {"id":"daily","label":"Diárias SIH","field":"dailyCount","type":"number","decimals":0,"totalField":"dailyCount"},
            {"id":"average","label":"Média diária","field":"averageDaily","type":"number","decimals":1,"totalField":"averageDaily"},
            {"id":"occupancy","label":"Ocupação registrada","field":"occupancyRate","type":"percent","decimals":1,"totalField":"occupancyRate"},
            {"id":"specialty","label":"Tipo de leito com mais diárias","field":"mainSpecialty","type":"text","sortField":"mainSpecialty"},
            {"id":"balance","label":"Saldo potencial","field":"potentialBalance","type":"number","decimals":1,"totalField":"potentialBalance"},
            {"id":"status","label":"Situação","field":"status","type":"text","sortField":"status"},
            {"id":"rejectionRate","label":"Rejeição (%)","field":"rejectionRate","type":"percent","decimals":1,"totalField":"rejectionRate"},
            {"id":"rejected","label":"AIHs rejeitadas","field":"rejectedCount","type":"number","decimals":0,"totalField":"rejectedCount"},
            {"id":"detail","label":"Detalhar","kind":"action","actionType":"detail"},
        ]
        notes=[
            f"As diárias do SIH são calculadas pelo intervalo entre entrada e saída, limitadas aos {month_days} dias da competência. Quando as datas não estão válidas, o relatório usa QT_DIARIAS ou DIAS_PERM.",
            "Ocupação registrada = diárias das AIHs processadas ÷ dias da competência ÷ leitos SUS do CNES. A consulta de leitos usa os dados atuais retornados pelo CNES, e não uma fotografia histórica da competência.",
            "Saldo potencial = leitos SUS menos a média diária processada e a média diária de permanência informada nas AIHs rejeitadas. Rejeições são uma possibilidade estimada, não uma internação confirmada.",
            "O tipo de leito em destaque é a categoria ESPEC da definição oficial SIH/TabWin com mais diárias processadas. UTI e UCI são campos separados no SIH; as AIHs abertas mostram as respectivas diárias.",
            "A taxa de rejeição é calculada como AIHs no RJ ÷ (AIHs no RD + AIHs no RJ). As faixas de situação são referências visuais do TabulaSUS, não uma classificação oficial do CNES/SIH.",
            *( [f"A última atualização de leitos informada pelo CNES nesta consulta é {max((str(value.get('updatedAt') or '') for value in beds_by_cnes.values()),default='')}." ] if any(value.get("updatedAt") for value in beds_by_cnes.values()) else [] ),
            *([f"O CNES não respondeu para {lookup_errors} estabelecimento(s); a ocupação e o saldo desses locais ficam sem cálculo até uma próxima consulta."] if lookup_errors else []),
            *([f"O CNES está indisponível para {sum(1 for item in beds_by_cnes.values() if item.get('stale'))} estabelecimento(s); seus leitos usam a última cópia válida, consultada em {time.strftime('%d/%m/%Y',time.localtime(max(float(item.get('cachedAt') or 0) for item in beds_by_cnes.values() if item.get('stale'))))}."] if any(item.get('stale') for item in beds_by_cnes.values()) else []),
        ]
    else:
        rows=[]
        for item in details_by_cnes.get(establishment,[]):
            row={**item,"label":item["aih"],"code":item["aih"],"period":f"{item['admission'] or 'Entrada não informada'} – {item['discharge'] or 'saída não informada'}"}
            rows.append(row)
        rows.sort(key=lambda row:(row["admission"] or "",row["aih"],row["status"]))
        processed_count=sum(1 for row in rows if row["status"]=="Processada")
        rejected_count=sum(1 for row in rows if row["status"]=="Rejeitada")
        day_total=sum(row["stayDays"] for row in rows if row["status"]=="Processada")
        kpis=[{"label":"AIHs nesta unidade","value":{"value":len(rows)}},{"label":"Processadas","value":{"value":processed_count}},{"label":"Rejeitadas","value":{"value":rejected_count}},{"label":"Diárias no mês","value":{"value":day_total}}]
        columns=[
            {"id":"aih","label":"AIH","kind":"primary","field":"aih","primaryField":"aih","secondaryField":"period","filterFields":["aih","period"],"sortField":"aih","type":"text"},
            {"id":"status","label":"Situação","field":"status","type":"text","sortField":"status"},
            {"id":"entry","label":"Entrada","field":"admission","type":"text","sortField":"rawAdmission"},
            {"id":"exit","label":"Saída","field":"discharge","type":"text","sortField":"rawDischarge"},
            {"id":"specialty","label":"Tipo de leito","field":"specialty","type":"text","sortField":"specialty"},
            {"id":"procedure","label":"Procedimento SIGTAP","field":"procedureName","primaryField":"procedureName","secondaryField":"procedureCode","sortField":"procedureName","type":"text"},
            {"id":"permanence","label":"Permanência","field":"permanenceDays","type":"number","decimals":0,"totalField":"permanenceDays"},
            {"id":"stayDays","label":"Diárias no mês","field":"stayDays","type":"number","decimals":0,"totalField":"stayDays"},
            {"id":"uti","label":"Diárias UTI","field":"utiDays","type":"number","decimals":0,"totalField":"utiDays"},
            {"id":"uci","label":"Diárias UCI","field":"uciDays","type":"number","decimals":0,"totalField":"uciDays"},
            {"id":"occurrence","label":"Ocorrências","field":"rejectionReason","type":"text","sortField":"occurrence","filterFields":["occurrence"]},
            {"id":"services","label":"Serviços profissionais","kind":"action","actionType":"services","actionLabel":"Serviços →"},
        ]
        notes=[
            "Cada linha representa uma AIH processada ou rejeitada associada ao estabelecimento selecionado. O botão Serviços consulta o SIH/SP para a mesma AIH.",
            "O intervalo de permanência é contado dentro da competência selecionada. As AIHs rejeitadas continuam identificadas como rejeitadas; sua permanência não é somada às diárias registradas.",
            *(["As críticas foram relacionadas pelo CNES e número da AIH ao arquivo SIH/ER. Quando o ER não está disponível, os motivos aparecem como não disponíveis."] if not er else []),
        ]
    bed_reference_date=max((str(value.get("updatedAt") or "") for value in beds_by_cnes.values()),default="")
    result={"ok":True,"report":"sih-rd-ocupacao","view":view,"file":" · ".join(item["source"].name for item in source_items),"files":[item["source"].name for item in source_items],"path":rd["relative"],"year":year,"month":month,"daysInMonth":month_days,"bedReferenceDate":bed_reference_date,"uf":uf,"state":PREDEFINED_UF_NAMES[uf],"municipality":municipality_name,"municipalityCode":municipality or None,"establishmentCode":establishment or None,"establishmentName":hospital_label(establishment) if establishment else None,"filters":filter_summary,"columns":columns,"metrics":[],"kpis":kpis,"rows":rows,"records":len(rows),"notes":notes,"cachedAt":time.time()}
    _attach_sigtap_source(result,sigtap_source)
    if progress: progress(97,"Finalizando totais, nomes oficiais e ocupação")
    cache_write(target,result,max_bytes=100_000_000,keep=30)
    return result

def _predefined_sih_occupancy_services(payload: dict[str,Any], uf: str, progress=None):
    if progress: progress(4,"Conferindo os serviços profissionais desta AIH")
    establishment=_report_code(str(payload.get("establishmentCode") or ""),7)
    aih=re.sub(r"\D","",str(payload.get("aih") or ""))
    if not establishment or len(re.sub(r"\D","",str(payload.get("establishmentCode") or "")))>7 or not aih or len(aih)>13:
        raise ValueError("A unidade e a AIH precisam estar identificadas para consultar os serviços profissionais.")
    sp=_sih_bed_component(payload,"professionalPath" if payload.get("professionalPath") else "path","professionalDbfPath" if payload.get("professionalDbfPath") else "dbfPath","SP",uf)
    year,month=sp["year"],sp["month"]
    count,_,_,fieldinfo=dbf_layout(sp["dbf"])
    _,definition=archive_def("SIH","SP")
    if definition is None: raise RuntimeError("A definição oficial dos serviços profissionais (SP) não está disponível.")
    options=_report_definition_options(definition)
    def option_for(field,basename=None):
        return next((item for item in options if item.get("field")==field and (basename is None or PurePosixPath(item.get("relation","").replace("\\","/")).name.lower()==basename.lower())),None)
    aliases={"aih":next((name for name in ("SP_NAIH","SP_AIH","N_AIH") if name in fieldinfo),None),"cns":next((name for name in ("SP_PF_DOC","SP_PF_CNS","SP_CNS") if name in fieldinfo),None),"admission":next((name for name in ("SP_DTINTER","DT_INTER") if name in fieldinfo),None),"discharge":next((name for name in ("SP_DTSAIDA","DT_SAIDA") if name in fieldinfo),None)}
    required={"SP_CNES":"SP_CNES","procedimento":"SP_ATOPROF","CBO":"SP_PF_CBO","quantidade":"SP_QTD_ATO","valor":"SP_VALATO","tipo de valor":"IN_TP_VAL"}
    missing=[label for label,field in required.items() if field not in fieldinfo]
    missing.extend(label for label,field in (("AIH",aliases["aih"]),("CNS do profissional",aliases["cns"])) if not field)
    if missing: raise ValueError("Esta competência não contém os campos necessários ao detalhamento profissional: "+", ".join(missing)+".")
    procedure_option=option_for("SP_ATOPROF","TB_SIGTAW.DBF")
    cbo_option=option_for("SP_PF_CBO","CBO.DBF")
    cnes_option=option_for("SP_CNES",f"TCNES{uf}.DBF") or option_for("SP_CNES","TCNESBR.DBF")
    value_option=option_for("IN_TP_VAL","TP_VAL.CNV")
    if not procedure_option or not cbo_option or not cnes_option: raise RuntimeError("A definição oficial do SIH/SP não contém as referências de hospitais, procedimentos e ocupações necessárias.")
    procedure_labels=_report_relation_index(relation_mapping("SIH",procedure_option),10)
    cbo_labels=_report_relation_index(relation_mapping("SIH",cbo_option),6)
    cnes_labels=_report_relation_index(relation_mapping("SIH",cnes_option),7)
    value_mapping=relation_mapping("SIH",value_option) if value_option else {}
    value_labels=_report_exact_relation_index(value_mapping,1)
    professional_codes={code for code,label in value_labels.items() if re.search(r"\bSP\b",str(label),re.I) and not re.search(r"\bSH\b",str(label),re.I)} or {"2","4","6"}
    professional_codes={_report_code(code,1) for code in professional_codes}
    professional_codes.discard("")
    archive=UPLOADS/"DEFINICOES"/"originais"/"TAB_SIH.zip"
    result_cache=cache_target("predefined-reports",{"report":"sih-bed-services-v2","source":cache_file_identity(sp["source"]),"dbf":cache_file_identity(sp["dbf"]),"definition":cache_file_identity(archive),"uf":uf,"cnes":establishment,"aih":aih})
    cached_result=cache_read(result_cache)
    if isinstance(cached_result,dict) and cached_result.get("ok") is True and time.time()-float(cached_result.get("cachedAt",0) or 0)<7*86400:
        if progress: progress(98,"Abrindo os serviços profissionais salvos neste computador")
        return cached_result
    fields=list(dict.fromkeys(name for name in (aliases["aih"],aliases["cns"],"SP_CNES","SP_ATOPROF","SP_PF_CBO","SP_QTD_ATO","SP_VALATO","IN_TP_VAL",aliases["admission"],aliases["discharge"]) if name and name in fieldinfo))
    positions={name:index for index,name in enumerate(fields)}
    pre_filter=[(aliases["aih"],aih),("SP_CNES",establishment),("IN_TP_VAL",sorted(professional_codes))]
    grouped={}
    processed=[0]
    def scan_progress(done,_total):
        if progress and count: progress(min(75,10+int(65*done/count)),f"Filtrando serviços da AIH · {done:,} de {count:,}".replace(",","."))
    act_decimals=int(fieldinfo["SP_QTD_ATO"]["decimals"])
    value_decimals=int(fieldinfo["SP_VALATO"]["decimals"])
    for record in iter_dbf_fields(sp["dbf"],fields,pre_filter=pre_filter,processed_counter=processed,scan_callback=scan_progress if progress else None):
        row_aih=re.sub(r"\D","",str(record[positions[aliases["aih"]]] or ""))
        if row_aih!=aih: continue
        cns=re.sub(r"\D","",str(record[positions[aliases["cns"]]] or ""))
        cnes=_report_code(record[positions["SP_CNES"]],7)
        procedure=_report_code(record[positions["SP_ATOPROF"]],10)
        cbo=_report_code(record[positions["SP_PF_CBO"]],6)
        admission=_report_date(record[positions[aliases["admission"]]]) if aliases["admission"] and aliases["admission"] in positions else ""
        discharge=_report_date(record[positions[aliases["discharge"]]]) if aliases["discharge"] and aliases["discharge"] in positions else ""
        period=" – ".join(value for value in (admission,discharge) if value) or f"Competência {month:02d}/{year}"
        acts=scaled_integer(record[positions["SP_QTD_ATO"]],act_decimals)
        value=scaled_integer(record[positions["SP_VALATO"]],value_decimals)
        key=(cnes,procedure,cns,cbo)
        current=grouped.get(key)
        if current is None: grouped[key]=[acts,value,1,period]
        else: current[0]=max(current[0],acts); current[1]+=value; current[2]+=1
    cns_list=sorted({key[2] for key in grouped if len(key[2])==15 and set(key[2])!={"0"}})
    cns_hashes={cns:hashlib.sha256(cns.encode("ascii")).hexdigest() for cns in cns_list}
    profiles_by_hash=_read_cnes_professional_cache_many(list(cns_hashes.values()))
    profiles={cns:profiles_by_hash[cns_hash] for cns,cns_hash in cns_hashes.items() if cns_hash in profiles_by_hash}
    pending=[cns for cns in cns_list if cns not in profiles]
    lookup_error=False
    if pending:
        if progress: progress(78,f"Consultando {len(pending)} CNS no cadastro oficial do CNES")
        first,available=cnes_professional_by_cns(pending[0],check_cache=False)
        if available:
            if first is not None: profiles[pending[0]]=first
            with ThreadPoolExecutor(max_workers=min(8,max(1,len(pending)-1)),thread_name_prefix="cnes-cns-aih") as executor:
                futures={executor.submit(cnes_professional_by_cns,cns,False):cns for cns in pending[1:]}
                for future in as_completed(futures):
                    cns=futures[future]
                    try:
                        profile,ok=future.result()
                        if ok and profile is not None: profiles[cns]=profile
                        elif not ok: lookup_error=True
                    except Exception: lookup_error=True
        else: lookup_error=True
    rows=[]
    total_acts=0
    total_value=0
    for (cnes,procedure,cns,cbo),(acts,value,records,period) in grouped.items():
        profile=profiles.get(cns,{})
        name=_report_label(profile.get("name") or "") or ("CNS não informado" if not cns else "Nome não localizado no CNES")
        cnes_cbo=next((item for item in profile.get("cbos",[]) if _report_code(item.get("code"),6)==cbo),None) if cbo else None
        cbo_name=_report_label(cbo_labels.get(cbo) or (cnes_cbo.get("label") if cnes_cbo else "") or "Ocupação não informada")
        procedure_name=_report_label(procedure_labels.get(procedure) or "Procedimento sem descrição SIGTAP")
        acts_value=float(Decimal(acts).scaleb(-act_decimals))
        money=float(Decimal(value).scaleb(-value_decimals))
        total_acts+=acts; total_value+=value
        rows.append({"aih":aih,"label":aih,"code":aih,"period":period,"establishment":_report_label(cnes_labels.get(cnes) or f"CNES {cnes}"),"cnes":cnes,
            "procedureCode":procedure,"procedureName":procedure_name,"professionalName":name,"cns":cns,"cbo":cbo,"cboName":cbo_name,
            "acts":acts_value,"value":money,"records":records})
    rows.sort(key=lambda row:(-row["value"],row["professionalName"].casefold(),row["procedureCode"],row["cns"]))
    columns=[
        {"id":"aih","label":"AIH / período","field":"aih","primaryField":"aih","secondaryField":"period","filterFields":["aih","period"],"sortField":"aih","type":"text"},
        {"id":"establishment","label":"Estabelecimento","field":"establishment","primaryField":"establishment","secondaryField":"cnes","secondaryPrefix":"CNES ","filterFields":["establishment","cnes"],"sortField":"establishment","type":"text"},
        {"id":"professional","label":"Profissional executor · CNS","field":"professionalName","primaryField":"professionalName","secondaryField":"cns","secondaryPrefix":"CNS ","sortField":"professionalName","type":"text"},
        {"id":"cbo","label":"CBO do profissional","field":"cboName","primaryField":"cboName","secondaryField":"cbo","secondaryPrefix":"CBO ","sortField":"cboName","type":"text"},
        {"id":"procedure","label":"Procedimento do ato","field":"procedureCode","primaryField":"procedureCode","secondaryField":"procedureName","sortField":"procedureCode","type":"text"},
        {"id":"acts","label":"Atos","field":"acts","type":"number","decimals":act_decimals,"totalField":"acts"},
        {"id":"value","label":"Valor do ato","field":"value","type":"currency","decimals":value_decimals,"totalField":"value"},
    ]
    result={"ok":True,"report":"sih-rd-ocupacao","view":"services","file":sp["source"].name,"path":sp["relative"],"year":year,"month":month,"uf":uf,"state":PREDEFINED_UF_NAMES[uf],"municipality":"","establishmentCode":establishment,"establishmentName":_report_label(cnes_labels.get(establishment) or f"CNES {establishment}"),"aih":aih,"columns":columns,"metrics":[],"kpis":[{"label":"Profissionais","value":{"value":len({row['cns'] for row in rows if row['cns']})}},{"label":"Procedimentos profissionais","value":{"value":len(rows)}},{"label":"Atos","value":{"value":float(Decimal(total_acts).scaleb(-act_decimals)),"decimals":act_decimals}},{"label":"Valor dos serviços","value":{"value":float(Decimal(total_value).scaleb(-value_decimals)),"decimals":value_decimals,"prefix":"R$ "}}],"rows":rows,"records":sum(row["records"] for row in rows),"notes":[
        "Fonte: SIH/SP da competência selecionada, filtrada pelo CNES do hospital e pelo número da AIH. Os atos são agrupados por procedimento, CNS e CBO.",
        "O nome do profissional e as ocupações são consultados no serviço oficial do CNES pelo CNS e mantidos em cache local. Os dados de vínculo refletem o cadastro disponível na consulta atual.",
        *(["O serviço do CNES não respondeu para todos os CNS. Os procedimentos, valores e identificadores do SIH/SP foram preservados."] if lookup_error else []),
        *( ["Esta AIH não possui lançamentos profissionais identificáveis no arquivo SIH/SP desta competência."] if not rows else [] ),
    ],"cachedAt":time.time()}
    if progress: progress(97,"Concluindo os serviços profissionais da AIH")
    cache_write(result_cache,result,max_bytes=20_000_000,keep=100)
    return result

def tabulate(payload, progress=None):
    if payload.get("predefinedReport")==CNES_SMALL_PHILANTHROPIC_HOSPITALS_REPORT_ID:
        return _cnes_small_philanthropic_hospitals_report(payload,progress)
    if payload.get("predefinedReport")=="sinasc-maternidades":
        return predefined_sinasc_maternity_detail(payload,progress) if payload.get("view")=="detail" else predefined_sinasc_maternity(payload,progress)
    if payload.get("predefinedReport")=="srag-semanal":
        return predefined_srag_weekly(payload,progress)
    if payload.get("predefinedReport")=="sisagua-residual-desinfetante":
        return predefined_sisagua_rad(payload,progress)
    if payload.get("predefinedReport")==CNES_VACCINE_ROOMS_REPORT_ID:
        return _cnes_vaccine_room_report(payload,progress)
    if payload.get("predefinedReport") in PQAVS_REPORTS or payload.get("predefinedReport") in {CHAGAS_REPORT_ID,MATERNAL_REPORT_ID,PNI_REPORT_ID,PNI_FACILITY_REPORT_ID}:
        return predefined_pqavs(payload,progress)
    if payload.get("predefinedReport")=="sim-mortalidade":
        return predefined_sim_mortality(payload,progress)
    if payload.get("predefinedReport")=="sim-mortalidade-infantil":
        return predefined_sim_infant_mortality(payload,progress)
    if payload.get("predefinedReport")==SINAN_WORKHEALTH_REPORT_ID:
        return predefined_sinan_workhealth(payload,progress)
    if payload.get("predefinedReport") in SINAN_AGRAVOS:
        return predefined_sinan_dengue(payload,progress)
    if payload.get("predefinedReport") in {"sia-pa-producao","sia-pa-belem","sia-pa-procedimentos"}:
        return predefined_sia_pa_production(payload,progress)
    if payload.get("predefinedReport") in SIA_APAC_REPORTS:
        return predefined_sia_apac(payload,progress)
    if payload.get("predefinedReport")=="sih-rd-producao":
        return predefined_sih_rd_production(payload,progress)
    if payload.get("predefinedReport")=="sih-rd-rejeicoes":
        return predefined_sih_rd_rejections(payload,progress)
    if payload.get("predefinedReport")=="sih-rd-fluxo":
        return predefined_sih_admission_flow(payload,progress)
    if payload.get("predefinedReport")=="sih-rd-ocupacao":
        return predefined_sih_bed_occupancy(payload,progress)
    if payload.get("predefinedReport")=="sih-sp-profissionais":
        return predefined_sih_sp_professionals(payload,progress)
    if progress: progress(2,"Conferindo os arquivos e as opções")
    raw_sources=payload.get("sources")
    if not isinstance(raw_sources,list) or not raw_sources:
        relative=payload.get("path",""); raw_sources=[{"path":relative,"dbfPath":payload.get("dbfPath") or converted_relative(relative)}]
    if len(raw_sources)>50: raise ValueError("É possível tabular até 50 arquivos na mesma execução.")
    sources=[]
    for item in raw_sources:
        if not isinstance(item,dict): raise ValueError("A lista de arquivos é inválida.")
        source=safe_file(item.get("path","")); canonical_relative=source.relative_to(UPLOADS).as_posix(); system,kind,filename_match=meta(source); uf=filename_match.group("uf").upper(); dbf=safe_dbf(item.get("dbfPath") or converted_relative(canonical_relative),canonical_relative)
        if sources and (system,kind,uf)!=(sources[0]["system"],sources[0]["kind"],sources[0]["uf"]): raise ValueError("Todos os arquivos precisam pertencer à mesma família, tipo de base e unidade da Federação.")
        sources.append({"source":source,"dbf":dbf,"system":system,"kind":kind,"uf":uf,"year":int(filename_match.group("year")),"month":int(filename_match.group("month")) if filename_match.group("month") else None})
    system,kind=sources[0]["system"],sources[0]["kind"]
    _,_,_,fieldinfo=dbf_layout(sources[0]["dbf"])
    fieldset=set(fieldinfo)
    sigtap_field=next((name for name in ("PA_PROC_ID","PROC_REA","SP_ATOPROF") if name in fieldset),None)
    if payload.get("sigtapFilters") and not sigtap_field:
        raise ValueError("Esta base não possui um código de procedimento compatível com o filtro SIGTAP.")
    sigtap_by_file={item["source"].name:_sigtap_procedure_filter(payload,item["year"],item["month"],fieldset,sigtap_field or "",item["dbf"]) for item in sources} if payload.get("sigtapFilters") else {}
    for item in sources[1:]:
        _,_,_,other=dbf_layout(item["dbf"])
        if set(other)!=fieldset or any((other[n]["type"],other[n]["length"],other[n]["decimals"])!=(v["type"],v["length"],v["decimals"]) for n,v in fieldinfo.items()):
            raise ValueError(f"O arquivo {item['source'].name} possui campos diferentes dos demais selecionados.")
    fields=[{"name":name,"type":info["type"],"length":info["length"],"decimals":info["decimals"]} for name,info in fieldinfo.items()]
    defname,definition,_=definition_for(system,kind,fields)
    rows,cols,selections,increments,group=parse_def(definition,fields)
    add_sp_identifier_options(kind,fieldset,rows)
    rowoption=next((item for item in rows if item["id"]==payload.get("row")),None)
    coloption=next((item for item in cols if item["id"]==payload.get("column")),None) if payload.get("column") else None
    if not rowoption: raise ValueError("Escolha uma linha disponível na definição.")
    if payload.get("column") and not coloption: raise ValueError("Escolha uma coluna disponível na definição.")
    raw_additional=payload.get("additionalColumns",[])
    if not isinstance(raw_additional,list) or len(raw_additional)>2: raise ValueError("Adicione no máximo duas dimensões extras ao resultado.")
    available_column_options={item["id"]:item for item in cols}
    additional_ids=list(dict.fromkeys(str(value) for value in raw_additional))
    if coloption and coloption["id"] in additional_ids: raise ValueError("A coluna principal já está incluída no resultado.")
    if any(option_id not in available_column_options for option_id in additional_ids): raise ValueError("Uma coluna adicional não pertence à definição deste arquivo.")
    additional_options=[available_column_options[option_id] for option_id in additional_ids]
    column_options=([coloption] if coloption else [])+additional_options
    rowfield=rowoption["field"]; colfield=coloption["field"] if coloption else ""
    raw_metrics=payload.get("metrics") or [payload.get("metric","FREQ")]
    if not isinstance(raw_metrics,list) or not 1<=len(raw_metrics)<=50: raise ValueError("Selecione de 1 a 50 incrementos.")
    metrics=list(dict.fromkeys(str(value).upper() for value in raw_metrics))
    valid_metrics={"FREQ","RECORDS",*(item["field"] for item in increments)}
    if any(metric not in valid_metrics for metric in metrics): raise ValueError("Um incremento escolhido não pertence à definição deste arquivo.")
    groupfield=(group or {}).get("field")
    metric_details=[]
    increment_labels={item["field"]:item["label"] for item in increments}
    for metric in metrics:
        numeric=groupfield if metric=="FREQ" and groupfield else metric if metric not in {"FREQ","RECORDS"} else ""
        if numeric and numeric not in fieldinfo: raise ValueError("Um campo numérico da definição não existe no DBF.")
        metric_details.append({"id":metric,"field":numeric,"decimals":fieldinfo[numeric]["decimals"] if numeric else 0,"label":(f"Frequência · {groupfield}" if metric=="FREQ" and groupfield else "Frequência de registros" if metric=="FREQ" else "Número de registros" if metric=="RECORDS" else increment_labels.get(metric,metric))})
    raw_filters=payload.get("filters",[])
    if not isinstance(raw_filters,list) or len(raw_filters)>300: raise ValueError("A lista de categorias selecionadas é inválida ou excede o limite de 300.")
    filter_option_groups={"selection":selections,"column":cols,"line":rows}
    available_filter_options={kind_name:{item["id"]:item for item in options} for kind_name,options in filter_option_groups.items()}
    filters=defaultdict(lambda:{"include":set(),"exclude":set()})
    for condition in raw_filters:
        option_type=str(condition.get("optionType") or "selection") if isinstance(condition,dict) else ""
        option_id=condition.get("option") if isinstance(condition,dict) else None
        if option_type not in available_filter_options or option_id not in available_filter_options[option_type]: raise ValueError("Um filtro não pertence à definição deste arquivo.")
        value=str(condition.get("value","" )).strip(); mode=str(condition.get("mode","include")).lower()
        if not value or len(value)>80 or mode not in {"include","exclude"}: raise ValueError("Uma categoria selecionada é inválida.")
        filters[(option_type,option_id)][mode].add(value)
    filter_specs=[(available_filter_options[option_type][option_id]["field"],conditions) for (option_type,option_id),conditions in filters.items()]
    excluded_filter_fields={rowoption["field"],*(item["field"] for item in column_options),*(available_filter_options[option_type][option_id]["field"] for option_type,option_id in filters)}
    result_filter_options=[]; seen_filter_fields=set()
    for option_type,options in filter_option_groups.items():
        for item in options:
            if item["field"] in excluded_filter_fields or item["field"] in seen_filter_fields: continue
            result_filter_options.append({"id":item["id"],"label":item["label"],"field":item["field"],"optionType":option_type}); seen_filter_fields.add(item["field"])
    column_filter=payload.get("columnFilter"); column_value=""
    if column_filter:
        if not isinstance(column_filter,dict) or not coloption or column_filter.get("option")!=coloption["id"]: raise ValueError("O valor selecionado não corresponde à coluna atual.")
        column_value=str(column_filter.get("value","" )).strip()
        if len(column_value)>80: raise ValueError("O valor da coluna excede 80 caracteres.")
    munfield=municipality_field(system,fieldset)
    requested_municipality=bool(str(payload.get("municipalityCode") or "").strip())
    municipality=municipality_code(payload,fieldset,munfield)
    usemun=bool(municipality)
    municipality_skipped=requested_municipality and not usemun and not munfield
    municipality_name=str(payload.get("municipalityName") or "").strip()[:80] if usemun else ""
    rowlabels=relation_mapping(system,rowoption); column_labels=[relation_mapping(system,item) for item in column_options]
    unclassified_mode=str(payload.get("unclassified","ignore")).lower()
    if unclassified_mode not in {"ignore","include","discriminate"}: raise ValueError("Tratamento de não classificados inválido.")
    suppress_rows=bool(payload.get("suppressRows",True)); suppress_columns=bool(payload.get("suppressColumns",True))
    save_records=bool(payload.get("saveRecords",False)); test_crc=bool(payload.get("testCrc",False))
    archive=UPLOADS/"DEFINICOES"/"originais"/f"TAB_{system}.zip"
    identity={"cacheVersion":9,"dbfs":[cache_file_identity(x["dbf"]) for x in sources],"definition":cache_file_identity(archive) if archive.is_file() else defname,"row":rowoption["id"],"columns":[item["id"] for item in column_options],"metrics":metrics,"municipalityCode":municipality,"municipalitySkipped":municipality_skipped,"filters":[[key,mode,sorted(values)] for key,state in filters.items() for mode,values in state.items()],"sigtap":payload.get("sigtapFilters"),"sigtapVersions":[pair[1].get("sha256") for pair in sigtap_by_file.values()],"columnFilter":{"option":coloption["id"],"value":column_value} if column_value and coloption else None,"unclassified":unclassified_mode,"suppressRows":suppress_rows,"suppressColumns":suppress_columns}
    target=cache_target("tabulations",identity)
    if not save_records and not test_crc:
        cached=cache_read(target)
        if cached is not None:
            if progress: progress(98,"Abrindo tabulação já calculada")
            return cached
    column_fields=[item["field"] for item in column_options]
    requested=[rowfield]+column_fields+[detail["field"] for detail in metric_details if detail["field"]]+[field for field,_ in filter_specs]
    names=list(dict.fromkeys(requested)); positions={name:index for index,name in enumerate(names)}
    row_index=positions[rowfield]; col_indices=[positions[field] for field in column_fields]; col_index=positions[colfield] if colfield else None
    filter_indexes=[(positions[field],conditions) for field,conditions in filter_specs]
    metric_indexes=[positions[detail["field"]] if detail["field"] else None for detail in metric_details]
    agg=defaultdict(int); rowtot=defaultdict(int); coltot=defaultdict(int); rowset=set(); colset=set(); totals=[0 for _ in metrics]
    records=0; excluded_unclassified=0; processed=0; indexes_by_file=[]; classified_cache={}
    total_to_scan=sum(dbf_layout(item["dbf"])[0] for item in sources)
    if progress: progress(5,"Lendo os registros")
    for item in sources:
        if test_crc: verify_dbc_against_dbf(item["source"],item["dbf"])
        sigtap_filter,sigtap_source=sigtap_by_file.get(item["source"].name,(None,None))
        selected_indexes=[] if save_records else None
        processed_file=[0]
        def scan_update(file_processed,_file_total):
            if progress and total_to_scan:
                progress(min(94,5+int(89*(processed+file_processed)/total_to_scan)),f"Lendo os registros · {processed+file_processed:,} de {total_to_scan:,}".replace(",","."))
        prefilters=([(munfield,municipality)] if usemun else [])+([sigtap_filter] if sigtap_filter else [])
        for record_index,record in iter_dbf_fields(item["dbf"],names,with_index=True,pre_filter=prefilters or None,processed_counter=processed_file,scan_callback=scan_update if progress else None):
            passed=True
            for index,condition in filter_indexes:
                value=record[index]
                if condition["include"] and value not in condition["include"]: passed=False; break
                if value in condition["exclude"]: passed=False; break
            if not passed: continue
            if column_value and record[col_index]!=column_value: continue
            raw_key=record[row_index] or "(vazio)"
            classified=classified_cache.get(raw_key)
            if classified is None:
                classified=category_is_classified(rowlabels,raw_key)
                classified_cache[raw_key]=classified
            if not classified and unclassified_mode=="ignore":
                excluded_unclassified+=1; continue
            key="\x00UNCLASSIFIED" if not classified and unclassified_mode=="include" else raw_key
            col=tuple(record[index] or "(vazio)" for index in col_indices) if col_indices else ("Total",)
            values=[]
            for detail,index in zip(metric_details,metric_indexes):
                if detail["id"]=="RECORDS" or (detail["id"]=="FREQ" and not groupfield): value=1
                else: value=scaled_integer(record[index],detail["decimals"])
                values.append(value)
            rowset.add(key); colset.add(col)
            if selected_indexes is not None: selected_indexes.append(record_index)
            records+=1
            for metric_index,value in enumerate(values):
                metric=metrics[metric_index]
                cell=(key,col,metric)
                if cell not in agg and len(agg)>=500000: raise ValueError("A combinação cria mais de 500 mil células. Escolha menos categorias ou remova a coluna.")
                agg[cell]+=value; rowtot[(key,metric)]+=value; coltot[(col,metric)]+=value; totals[metric_index]+=value
            if len(rowset)>50000 or len(colset)>250: raise ValueError("A tabulação ultrapassou o limite prático de linhas ou colunas. Escolha outra combinação.")
        processed+=processed_file[0]
        if selected_indexes is not None: indexes_by_file.append(selected_indexes)
        if progress and total_to_scan: progress(min(94,5+int(89*processed/total_to_scan)),f"Lendo os registros · {processed:,} de {total_to_scan:,}".replace(",","."))
    if progress: progress(95,"Montando a tabela e os totais")
    def ordered_codes(mapping,observed,suppress):
        values=set(observed)
        if not suppress and mapping: values.update(code for code in mapping.keys() if code!="\x00ranges")
        order={code:index for index,code in enumerate(code for code in mapping if code!="\x00ranges")}
        return sorted(values,key=lambda code:(order.get(code,1000000000),code))
    raw_rows=ordered_codes(rowlabels,rowset,suppress_rows)
    if column_options:
        dimension_codes=[ordered_codes(mapping,{key[index] for key in colset},suppress_columns) for index,mapping in enumerate(column_labels)]
        if suppress_columns:
            orders=[{code:index for index,code in enumerate(codes)} for codes in dimension_codes]
            raw_columns=sorted(colset,key=lambda values:tuple((orders[index].get(code,1000000000),code) for index,code in enumerate(values)))
        else:
            combinations=1
            for values in dimension_codes: combinations*=len(values)
            if combinations>250: raise ValueError("As dimensões escolhidas geram mais de 250 colunas. Ative Suprimir colunas zeradas ou escolha menos dimensões.")
            raw_columns=list(product(*dimension_codes))
    else: raw_columns=[("Total",)]
    if suppress_rows:
        raw_rows=[key for key in raw_rows if any(rowtot[(key,metric)]!=0 for metric in metrics)]
    if column_options and suppress_columns:
        raw_columns=[codes for codes in raw_columns if any(coltot[(codes,metric)]!=0 for metric in metrics)]
    output_column_count=len(raw_columns)*len(metrics) if column_options else len(metrics)
    if output_column_count>250: raise ValueError("As categorias e medidas gerariam mais de 250 colunas. Escolha menos dimensões ou medidas.")
    dimension_names=[(" · ".join(f"{option['label']}: {cnv_label(mapping,code)}" for option,mapping,code in zip(column_options,column_labels,codes)) if len(column_options)>1 else cnv_label(column_labels[0],codes[0])) for codes in raw_columns] if column_options else []
    display_columns=[f"{name} · {detail['label']}" for name in dimension_names for detail in metric_details] if column_options and len(metrics)>1 else dimension_names if column_options else ([detail["label"] for detail in metric_details] if len(metrics)>1 else ["Total"])
    result_rows=[]
    for key in raw_rows[:5000]:
        if key=="\x00UNCLASSIFIED": label="Não classificados"
        else: label=cnv_label(rowlabels,key)
        if column_options and len(metrics)>1:
            values=[scaled_text(agg[(key,col,metric)],detail["decimals"]) for col in raw_columns for metric,detail in zip(metrics,metric_details)]
        elif column_options:
            values=[scaled_text(agg[(key,col,metrics[0])],metric_details[0]["decimals"]) for col in raw_columns]
        elif len(metrics)>1:
            values=[scaled_text(rowtot[(key,metric)],detail["decimals"]) for metric,detail in zip(metrics,metric_details)]
        else: values=[scaled_text(rowtot[(key,metrics[0])],metric_details[0]["decimals"])]
        item={"key":"" if key=="\x00UNCLASSIFIED" else key,"label":label,"values":values,"unclassified":key=="\x00UNCLASSIFIED"}
        if len(metrics)==1: item["total"]=scaled_text(rowtot[(key,metrics[0])],metric_details[0]["decimals"])
        result_rows.append(item)
    if column_options and len(metrics)>1:
        column_totals=[scaled_text(coltot[(col,metric)],detail["decimals"]) for col in raw_columns for metric,detail in zip(metrics,metric_details)]
        total=None
    elif column_options:
        column_totals=[scaled_text(coltot[(col,metrics[0])],metric_details[0]["decimals"]) for col in raw_columns]
        total=scaled_text(totals[0],metric_details[0]["decimals"])
    elif len(metrics)>1:
        column_totals=[scaled_text(value,detail["decimals"]) for value,detail in zip(totals,metric_details)]
        total=None
    else:
        column_totals=[scaled_text(totals[0],metric_details[0]["decimals"])]; total=scaled_text(totals[0],metric_details[0]["decimals"])
    result={"ok":True,"definition":defname,"uf":sources[0]["uf"],"rowDimension":{"id":rowoption["id"],"label":rowoption["label"],"field":rowfield},"column":coloption["id"] if coloption else None,"metrics":[{"id":m["id"],"label":m["label"]} for m in metric_details],"metric":metric_details[0]["label"] if len(metrics)==1 else f"{len(metrics)} incrementos","records":records,"processedRecords":processed,"excludedUnclassified":excluded_unclassified,"total":total,"totalsByMetric":[scaled_text(value,detail["decimals"]) for value,detail in zip(totals,metric_details)],"columnTotals":column_totals,"municipalityApplied":usemun,"municipalitySkipped":municipality_skipped,"municipalityCode":municipality or None,"municipalityName":municipality_name or None,"municipalityField":munfield if usemun else None,"appliedFilters":sum(len(state["include"])+len(state["exclude"]) for state in filters.values())+(1 if column_value else 0)+len(payload.get("sigtapFilters") or {}),"columns":display_columns,"columnDimensions":[{"id":item["id"],"label":item["label"],"field":item["field"]} for item in column_options],"filterOptions":result_filter_options,"availableColumns":[{"id":item["id"],"label":item["label"],"field":item["field"]} for item in cols],"additionalColumns":additional_ids,"rows":result_rows,"totalCategories":len(raw_rows),"truncated":len(raw_rows)>5000,"files":[x["source"].name for x in sources],"unclassifiedMode":unclassified_mode,"suppressRows":suppress_rows,"suppressColumns":suppress_columns,"crcTested":test_crc}
    if sigtap_by_file: result["sigtapSources"]=[status for _,status in sigtap_by_file.values()]
    if save_records:
        if progress: progress(97,"Salvando os registros selecionados")
        token=secrets.token_hex(16)
        saved=save_dbf_records([x["dbf"] for x in sources],indexes_by_file,token)
        result["savedRecords"]={"url":"download.php?token="+token,"name":saved.name,"count":records}
    if not save_records and not test_crc: cache_write(target,result,max_bytes=10_000_000)
    if progress: progress(99,"Preparando o resultado")
    return result

def tabwin_handle(payload):
    action=payload.get("action")
    if action=="download_start": return start_report_download(payload)
    if action=="download_status": return tabulation_status(payload.get("job_id",""))
    if action=="catalog": return catalog()
    if action=="delete_file": return delete_library_file(payload)
    if action=="schema": return schema(payload.get("path",""))
    if action=="preset_list": return saved_presets(payload.get("path",""))
    if action=="preset_save": return save_preset(payload)
    if action=="preset_get": return get_preset(payload)
    if action=="preset_delete": return delete_preset(payload)
    if action=="column_values": return column_values(payload)
    if action=="category_values": return category_values(payload)
    if action=="predefined_filter_options": return predefined_filter_options(payload)
    if action=="tabulate": return tabulate(payload)
    if action=="tabulate_start": return start_tabulation(payload)
    if action=="tabulate_status": return tabulation_status(payload.get("job_id",""))
    if action=="convert_start": return start_conversion(payload.get("path",""))
    if action=="convert_status": return conversion_status(payload.get("job_id",""))
    raise ValueError("Ação de tabulação inválida.")

if __name__ == "__main__":
    import sys
    if len(sys.argv)>2 and sys.argv[1]=="--worker":
        run_conversion_worker(sys.argv[2]); raise SystemExit(0)
    if len(sys.argv)>2 and sys.argv[1]=="--tabulate-worker":
        run_tabulation_worker(sys.argv[2]); raise SystemExit(0)
    try:
        if hasattr(sys.stdin,"reconfigure"): sys.stdin.reconfigure(encoding="utf-8")
        request=json.load(sys.stdin)
        result=tabwin_handle(request)
        sys.stdout.write(json.dumps(result,ensure_ascii=True,default=str))
    except Exception as exc:
        sys.stdout.write(json.dumps({"ok":False,"error":str(exc)},ensure_ascii=True))
        raise SystemExit(2)
