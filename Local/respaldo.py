"""Respaldo y restauración fuera de línea del CRM de crm."""
from pathlib import Path
import os, sqlite3, hashlib, tempfile, shutil
from contextlib import closing
from datetime import datetime

def require(test, message):
    if not test:raise RuntimeError(message)

def validate(path):
    path=Path(path).resolve()
    require(path.is_file() and path.stat().st_size>0,'No existe '+str(path))
    for ext in ('-journal','-wal','-shm'):
        require(not Path(str(path)+ext).exists(),'Cierra el servidor y revisa los archivos auxiliares de SQLite.')
    with closing(sqlite3.connect(path.as_uri()+'?mode=ro',uri=True,timeout=3)) as db:
        require(db.execute('PRAGMA integrity_check').fetchall()==[('ok',)],'Error de integridad')
        require(not db.execute('PRAGMA foreign_key_check').fetchall(),'Hay relaciones inválidas')
        digest=hashlib.sha256()
        for line in db.iterdump():digest.update((line+'\n').encode())
        counts={n:db.execute('SELECT COUNT(*) FROM '+n).fetchone()[0] for n in
            ('clientes','contactos','oportunidades','actividades','tareas','catalogo_acciones','configuracion')}
        if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='seguimientos'").fetchone():
            counts['seguimientos']=db.execute('SELECT count(*) FROM seguimientos').fetchone()[0]
        return digest.hexdigest(),counts

def snapshot(path,folder):
    check=validate(path)
    folder.mkdir(exist_ok=True)
    out=folder/('crm_'+datetime.now().strftime('%Y%m%d_%H%M%S_%f')+'.db')
    with closing(sqlite3.connect(path.resolve().as_uri()+'?mode=ro',uri=True)) as src,closing(sqlite3.connect(out)) as dest:
        src.backup(dest)
    require(validate(out)==check,'El respaldo difiere de la base actual.')
    return out

def restore(root,source):
    folder=root/'Respaldos'
    target=root/'Datos'/'crm.db'
    require(source.resolve().parent==folder.resolve() and source.suffix=='.db','Selecciona un archivo de Respaldos.')
    signature=validate(source)
    target.parent.mkdir(exist_ok=True)
    original=snapshot(target,folder) if target.exists() else None
    with tempfile.TemporaryDirectory(dir=target.parent) as td:
        staged=Path(td)/target.name
        shutil.copyfile(source,staged)
        require(validate(staged)==signature,'No se pudo verificar la copia.')
        if original:
            require(validate(target)==validate(original),'La base cambió durante la restauración.')
        else:require(not target.exists(),'Ya hay una base en el destino.')
        os.replace(staged,target)
    require(validate(target)==signature,'Revisa la restauración.')
    return original

if __name__=='__main__':
    root=Path(__file__).resolve().parents[1]
    options=sorted((root/'Respaldos').glob('crm_*.db'),reverse=True)
    print('Cierra el CRM y pausa la sincronización antes de restaurar.')
    for i,item in enumerate(options,1):print(i,item.name)
    if options:
        i=int(input('Número de respaldo (0 cancela): '))
        if 1<=i<=len(options):
            file=options[i-1]
            print(file.name,validate(file)[1])
            if input('Escribe RESTAURAR para reemplazar la base activa: ')=='RESTAURAR':
                print('Restauración verificada. Respaldo previo:',restore(root,file))
    else:print('No hay respaldos en Respaldos.')
