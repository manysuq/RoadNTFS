#!/usr/bin/env python3
"""Regenerate the morning scoreboard from already-fetched Git objects. No device I/O."""
import json,re,subprocess as sp,statistics as st
from pathlib import Path
here=Path(__file__).resolve().parent
def git(*a): return sp.check_output(['git','-C',str(here),*a],text=True).strip()
def ratios(s,t): return [x/y for x,y in zip(s,t)]
def num(x): return f'{x:.2f}'
def ratio_cell(xs):return f'{st.median(xs):.3f}× ('+', '.join(f'{x:.3f}' for x in xs)+')'
def get(sha,file):
 r=git('rev-parse',sha+'^{commit}'); return git('show',r+':research/'+file),f'https://github.com/manysuq/RoadNTFS/blob/{r}/research/{file}'
out=['# RoadNTFS: сравнительные замеры записи','',
'Облачная QEMU TCG, синтетические NTFS-образы. Набор строк ниже не является сравнением версий на одном бенчмарке: сравнивать можно только внутри одной строки. 1,00× означает равное время; 2,00× означает, что экспериментальному драйверу потребовалось вдвое больше времени. Все проверенные изменения в отдельных черновиках, не в основной ветке.',
'','Время — медианы по режимам в миллисекундах; коэффициент — медиана **парных** отношений с тремя индивидуальными значениями (шесть для 16 МиБ). Эти две статистики не обязаны давать одно и то же. Если не отмечено иначе, измерен путь после открытия файла до завершения последнего unmount, а не только fsync. Счётчики относятся к гостевому блочному устройству; это не измерения физического SSD.','',
'| Нагрузка / вариант | Road, мс | ntfs3, мс | Road/ntfs3, по парам | Запись КиБ · flush (Road / ntfs3) | Источник |',
'|---|---:|---:|---|---|---|']
def disk(row):
 for wk,fk in [('total_wr','total_flushes'),('work_wr','work_fl'),('wr','flush'),('wr','fl'),('write_sectors','flush')]:
  if wk in row and fk in row:return int(row[wk])*.5,int(row[fk])
 return None
def disp(vals):
 u=sorted(set(vals));return f'{u[0]:g}' if len(u)==1 else f'{u[0]:g}–{u[-1]:g}'
def put(desc,n,k,path,mode,key='total_ns',label=None,sub=None,other='ntfs3'):
 blob,url=get(k,path+'.json'); data=json.loads(blob); data=data[sub] if sub is not None else data
 cases=next((data[v] for v in ['rows','cases','runs'] if v in data),data) if isinstance(data,dict) else data
 def rows(name):return sorted([r for r in cases if r.get('driver',r.get('mode'))==name],key=lambda r:r['trial'])
 a,b=rows(mode),rows(other);assert a and len(a)==len(b) and [r['trial'] for r in a]==[r['trial'] for r in b],(path,mode,other)
 x,y=([r[key]/1e6 for r in v]for v in [a,b])
 def ds(v):
  z=[disk(r) for r in v];return disp([j[0]for j in z])+' · '+disp([j[1]for j in z]) if all(z) else '—'
 io=ds(a)+' / '+ds(b) if key in ['total_ns','warm_ns'] else '—'
 out.append(f'| {desc} | {num(st.median(x))} | {num(st.median(y))} | {ratio_cell(ratios(x,y))} | {io} | [#{n}·{k[:7]}]({url}) |')
# Matched apples-to-apples core: same native target/scratch bytes, extents and
# private allocations, but F's standby name+initial selector differ by design.
blob,matched_url=get('f04651d','ownership-fragmented-window/same-input-S-F-stock.json')
mat=json.loads(blob)['results']
for prof,title in [('64x16K','64×16 КиБ, fsync после каждой'),('128x128K','16 МиБ (128×128 КиБ), fsync каждый МиБ')]:
 for mode,mt in [('F','полный redo DATA+SI'),('S','обмен выделенными кластерами+SI')]:
  a,b=(sorted([r for r in mat if r['profile']==prof and r['driver']==m],key=lambda r:r['trial'])for m in (mode,'stock'))
  assert len(a)==len(b)==3
  for key,scope in [('warm_ns','от открытия до unmount'),('cold_ns','включая холодный mount')]:
   x,y=([r[key]/1e6 for r in v]for v in [a,b])
   io='—' if key=='cold_ns' else ' / '.join(disp([r['write_sectors']*.5 for r in v])+' · '+disp([r['flush']for r in v])for v in (a,b))
   out.append(f'| **Общая матрица:** {title}, {mode} ({mt}), {scope} | {num(st.median(x))} | {num(st.median(y))} | {ratio_cell(ratios(x,y))} | {io} | [#46 · 18 гостей]({matched_url}) |')
put('6 разных файлов, 280 MFT записей, 12×16 КиБ/fsync: оконная полная проверка каждого владельца',47,'2f7037e','native-census-window/six-files-280-records','window')
blob,url=get('9d03951','ownership-swap/EXTENT_IO.md')
d={}
for i,typ,w1,f1,w2,f2,dr in re.findall(r'^\| (\d+) \| (native|extent|128 KiB plug) \| ([\d.]+) \| ([\d.]+) \| ([\d.]+) \| ([\d.]+) \| ([\d.]+) \|$',blob,re.M):
 d[(int(i),typ)]=list(map(float,[w1,f1,w2,f2,dr]))
for desc,k in [('2×16 МиБ целиком, неактивный extent',5),('16 МиБ: первый durable pwrite+fsync, без финального unmount',2)]:
 x,y=([sum(d[(i,t)][:k])for i in range(1,7)] for t in ('extent','native'))
 out.append(f'| {desc} | {num(st.median(x))} | {num(st.median(y))} | {ratio_cell(ratios(x,y))} | — | [9d03951]({url}) |')
put('64×16 КиБ, единая схема: только S',22,'2af6122','unified-range/fair-results','S')
put('64×16 КиБ, единая схема: только F',22,'2af6122','unified-range/fair-results','F')
put('64×16 КиБ, F без снятия native Dirty между fsync',22,'2af6122','fixed-session-open/paired-results','held')
put('64×16 КиБ, обычный полный DATA WAL',22,'2af6122','packed-baseline/fullpage-64x16k','generic')
put('64×16 КиБ, полная страница без чтения предшественника',22,'2af6122','packed-baseline/fullpage-64x16k','fullpage')
put('64×16 КиБ, одна pending F-публикация',27,'4cc6796','fixed-durable-overlay/paired-results','overlay')
put('64×16 КиБ, двухслотовый F с отложенным HOME',31,'f7a62a9','fixed-checkpoint-pipeline/matched-64x16k','pipeline')
put('64×16 КиБ, F с одной проверкой владения на вызов',31,'f7a62a9','fixed-scope-proof/matched-64x16k','shared')
put('8×(16 КиБ запись + fsync + 16 МиБ чтение и сравнение)',29,'ed24f85','fixed-cache-range/results','range')
for desc,n,k,p,m in [
 ('16×8 КиБ разнесённые страницы, базовая смена владельцев',20,'d060667','ownership-range/range-paired-results','road'),
 ('16×8 КиБ, общий native guard на сессию',21,'d1a4fd4','ownership-session/session-paired-results','road'),
 ('16×8 КиБ, отложенная публикация HOME',23,'adf8633','ownership-super/super-paired-results','road'),
 ('16×8 КиБ, резерв уменьшен с 16 МиБ до 256 КиБ',28,'1fab1a1','ownership-pool-write/matched-16x8k','road'),
 ('40×8 КиБ вперёд, явный возврат 64 страниц',30,'b6147e8','ownership-turnover/forward-3-pairs','road'),
 ('40×8 КиБ вперёд, скользящий обмен',36,'e264470','ownership-sliding/paired-forward','sliding'),
 ('27×8 КиБ O_DSYNC+fsync: исходная общая S/F',35,'0362b3d','ownership-coalesced-eviction/pressure27-latin','joint'),
 ('Тот же след: S с ограниченным обменом',35,'0362b3d','ownership-coalesced-eviction/pressure27-latin','combined'),
 ('Тот же след, другая серия: S/F с раздельными content/layout',34,'c4a16cd','compact-joint-layout/paired-results','layout'),
 ('Тот же след, другая серия: подготовленная общая S/F',34,'82fbde0','compact-joint-prepared/paired-results','prepared'),
 ('Тот же след, другая серия: S с проекцией слотов',38,'52fc749','ownership-slot-projection/steady-27','projected')]:put(desc,n,k,p,m)
for grp in ['1','8']:
 for desc,key in [('warm','warm_ns'),('cold mount → unmount','cold_total_ns')]:
  put('16×128 КиБ O_RDWR, fsync через '+('128 КиБ' if grp=='1' else '1 МиБ')+', '+desc,39,'3cb8c02','ownership-wide/paired-128k','vector',key,sub=grp,other='stock')
put('16×128 КиБ одного диапазона, 2 fsync по 8 записей: 256 КиБ уникальных байтов',39,'eb21a82','ownership-wide/hot-repeat-128k','vector','warm_ns',other='stock')
put('64×16 КиБ, один inode, двухбанковый полный DATA WAL',45,'b92bed6','twin-bank-data/single-64x16k','pipeline')
put('2×24×16 КиБ, два inode параллельно, двухбанковый полный DATA WAL',45,'b92bed6','twin-bank-data/dual-24x16k','pipeline')
put('64×16 КиБ, один inode, двухбанковый полный DATA WAL **с native mtime/ctime**',47,'d2d4fb3','cohort-native-times/single-64x16k','pipeline')
put('2×24×16 КиБ, 2 файла, строго последовательно: ожидание второго только при наличии dirty кандидата',42,'f3bd7c0','multifile-opportunity/serial-2x24','adaptive')
put('2×24×16 КиБ, 2 свободно бегущих писателя: та же политика',42,'f3bd7c0','multifile-opportunity/free-2x24','adaptive')
put('16 МиБ, 128×128 КиБ, разнесённые исходные native FILE, fsync по 1 МиБ, **с native mtime/ctime**',46,'f615945','ownership-fragmented-window/stamped-stream-latin','stamped','warm_ns',other='stock')
put('Та же серия с метками: cold mount → unmount',46,'f615945','ownership-fragmented-window/stamped-stream-latin','stamped','cold_ns',other='stock')
put('Два файла: 2×24 синхронизированных 16 КиБ, без группировки',42,'ba9d703','multifile-cohort/paired-dual-24x16k','separate')
put('Два файла: 2×24 синхронизированных 16 КиБ, объединённый WAL',42,'ba9d703','multifile-cohort/paired-dual-24x16k','cohort')
put('Полные 16 МиБ: 128×128 КиБ, fsync по 1 МиБ, cap=1 МиБ',41,'2236af3','ownership-span-window/full-16m-latin','span256','warm_ns',other='stock')
put('Тот же полный поток 16 МиБ, включая cold mount и unmount',41,'2236af3','ownership-span-window/full-16m-latin','span256','cold_total_ns',other='stock')
for n,k,p,m,d in [(23,'adf8633','ownership-super/super-paired-results','road','полный исходный контроль'),(25,'bfa3f44','ownership-super/cold-affine-paired-results','road','ускоренный полный контроль'),(33,'734a66d','ownership-leaf/clean-rw-latin','strict','строгая проверка всего файла'),(33,'734a66d','ownership-leaf/clean-rw-latin','on_touch','проверка при первом доступе')]:
 put('16×8 КиБ, cold mount → unmount: '+d,n,k,p,m,'mount_to_drain_ns')
 if n==33:put('16×8 КиБ, warm: '+d,n,k,p,m,'total_ns')
# Independent historical read-only workloads. Report the stat per round
# (median of its repeats), then all three Road/native ratios in that order.
import csv,io
rk=git('rev-parse','2af6122^{commit}')
def read_blob(name):return git('show',rk+':'+name)
rr=list(csv.DictReader(io.StringIO(read_blob('results/readperf/all-benchmark-samples.csv'))))
out+=['','### Чтение: отдельный RO-драйвер и отдельные тесты',
      'Это прежние замеры одинаковых данных в гостевом page cache: cold — после сброса кэша гостя, не физически холодный SSD. Они не измеряют ни запись, ни чтение через новый незакрытый DATA-журнал. Здесь снова приведено **время Road / время ntfs3**, не обратный коэффициент. В каждой из трёх серий контрольный результат — медиана повторов.','',
      '| Нагрузка | Кэш | Road, мс | ntfs3, мс | Road/ntfs3 по сериям | Источник |',
      '|---|---|---:|---:|---|---|']
def ro_line(name,cache,x,y,url):out.append(f'| {name} | {cache} | {num(st.median([v for group in x for v in group]))} | {num(st.median([v for group in y for v in group]))} | {ratio_cell(ratios([st.median(j)for j in x],[st.median(j)for j in y]))} | [сырые замеры]({url}) |')
for task,name in [('seq64MiB','64 МиБ последовательно'),('random4KiB','2048 случайных чтений по 4 КиБ'),('list180x10','Список 180 записей каталога ×10')]:
 for state in ['cold','warm']:
  def times(driver):
   return [[float(r['ms'])for r in rr if r['run']=='readperf-final-bench-'+str(i) and r['workload']==task and r['cache']==state and r['driver']==driver]for i in [1,2,3]]
  x,y=times('rustntfs'),times('ntfs3');assert all(len(z)==3 for z in x+y)
  ro_line(name,state,x,y,f'https://github.com/manysuq/RoadNTFS/blob/{rk}/results/readperf/all-benchmark-samples.csv')
ff=read_blob('results/readspan-compare-raw.txt')
for target,name in [('4096-runs random4K cold','4096 экстентов: случайные чтения по 4 КиБ'),('81-runs seq128K cold','81 экстент: последовательное чтение по 128 КиБ')]:
 a=[];b=[]
 for l in ff.splitlines():
  if not l.startswith('READSPAN_COMPARE '+target+':'):continue
  mat=re.search(r'; new [0-9.]+ \[([^]]+)\]; native [0-9.]+ \[([^]]+)\]',l);assert mat,l
  a.append([float(v)for v in mat[1].split(',')]);b.append([float(v)for v in mat[2].split(',')])
 assert len(a)==3 and all(len(z)==6 for z in a+b)
 ro_line(name,'cold',a,b,f'https://github.com/manysuq/RoadNTFS/blob/{rk}/results/readspan-compare-raw.txt')
out+=['','### Что именно доказано','',
'* [#57: раздельные content/layout generations и native SI в общем S/F4](https://github.com/manysuq/RoadNTFS/blob/92a8ee6f8cea896a223a720f76c721189d06bcf2/research/s-separate-layout/README.md). RTL5 canonical H/D/C привязывает отдельный layout counter, возрастающий только S, к content generation каждой записи и prior/base C. Target native USA и mtime/ctime по content, reserve native USA по layout; нулевой layout сохраняет весь исходный reserve FILE побайтно. Пропущен только 4-КиБ native HOME group при полном совпадении ожидаемого C/future и проверенных current bytes. Native DATA/WAL/D/C/target-SI fencing неизменён. 9 matched RTJ4/RTL5 pairs, ещё 4 repeated pairs (split F-only/pressure), 5 wide S-only regressions (actual 2047-page partial EOF), 31 full exact 128-МиБ postimages, 520 normal pwrite/500 fsync, 124 Road mounts, 31 stock readonly reopens. Три matched повтора: split F-only native HOME 32→16 blocks, total 1216→1152 КиБ (−5,26%), 92 flush; pressure 40→23, total 1744→1676 КиБ (−3,90%), 137 flush; shared group/all-S bytes unchanged. Медиана суммы fsync 118.77→128.45 мс F-only и 259.96→268.77 pressure, пары разных знаков, не доказано ускорение. #34 мог убирать весь FILE HOME и fence без SI; здесь native SI сохранён. Только normal registered preallocated files, без изменения реальных дисков или аварийной квалификации.',
'* [#56: общий bounded F1..F4 native S/F chooser и две WAL банки](https://github.com/manysuq/RoadNTFS/blob/d9356caba79fd55b7341929977f910fc7d773778/research/s-joint-f4/README.md). Новый отдельный RTJ4 с 38 native control pages (22..37: два банка до 4 OLD + 4 NEW physical pages), счётчик и VCN в D, полный CRC и native SI/FILE/HOME/C ordering сохранены. 11 exact ordinary native volumes на одном .ko, 140 pwrite/131 fsync, 65 S/75 F, F1/F2/F3/F4 counts 19/5/5/46. Смешанные cross-extent, matched partial EOF, staged/borrowed, F4 на недавно выбранных S native reserve-origin extents. Два реальных 34-window pressure traces, 17 S/17 F4 каждый, 32 native-capacity и 2 relative-capacity fallback, возвращение S после освобождения map capacity. Плюс 5 S-only exact regressions, включая actual 2047-page partial window. Итого 16 полных 128-МиБ postimages, 180 pwrite/161 fsync, 100 S/75 F, 64 Road mount cycles и 16 stock read-only reopens. Same-seed сумма семи fsync S/F1/F4 48.26/43.48/62.39 мс aligned, 54.65/53.97/58.54 partial; одна серия, не speedup, теперь реальный multi-block capacity fallback. F4 bounded 16 КиБ physical windows, не произвольное расширение/несколько файлов; unclosed selected F по-прежнему отказан, без аварийной или физической квалификации.',
'* [#55: общий native S/F1 buffered chooser и одна D-цепочка](https://github.com/manysuq/RoadNTFS/blob/d49fbec5fbf9a0d40829465cfe6140b2c626e39c/research/s-joint-f1/README.md). На #54 одной сборкой и одним новым H/D/C форматом, F1 сохраняет выбранную координату, полный physical OLD+NEW в двух банках существующего control (стр.12–15), D и whole-target CRC те же, native SI и DATA HOME/C перед ACK; S сохраняет ownership exchange. Политика opt-in: small F1 или только доказанная будущая capacity, никак не current owner/I/O failure. 5 mixed native fixtures aligned/partial, borrowed/staged, 92 pwrite/86 fsync, 43 S и 46 F1. Два реальных capacity traces: first proposed 33 physical runs при пределе 32; по 17 S/17 F, 14S→10F→2S→7F→1S, independent native oracle точно предсказал route/checkpoint, байты и return-to-S. 5 дополнительных S-only regression volumes на том же .ko, включая реальное 2047-page partial окно. Всего 10 полных 128-МиБ postimages, 132 pwrite, 116 fsync, 78 S/46 F1, 40 ordinary mount cycles, 10 stock native readback, проверены точные SI, DATA, reserve/WAL/bitmap/control. Только F1, не generic F #49; relative capacity branch не понадобился в этих тестах; незакрытый selected F отказывается, никакой аварийной/физической квалификации или perf-claim.',
'* [#54: общий S native logical EOF и allocated-extent path](https://github.com/manysuq/RoadNTFS/blob/cd3d7cf785a6059368646eebf815cf37695f1912/research/s-logical-eof/README.md). Один новый versioned registration/record формат и один фактический .ko для aligned и partial EOF, native SI, staged и borrowed source, verified lengths per mount; точные allocated spans от общего cached FILE parser. Partial terminal pair с равным logical remainder не раскрывает скрытые физические suffix; borrowed tail собирается в отдельной 4-КиБ странице без изменения logical folio slack. 9 отдельных native volumes (1537/47, 4099/83 aligned или partial, а также 4099/2048 tail 2049 байт с actual 2047-page wave) и одновременно смонтированная mixed aligned/partial пара в одном загруженном модуле. Отличающиеся ненулевые physical slack patterns сохранены; 88 pwrite, 66 fsync, 44 mount cycles, 11 stock read-only readback, 11 полных независимых 128-МиБ postimages совпали. Обычная попытка роста отказана. Это функциональный шаг, не perf-серия; пока только зарегистрированные fixed nonresident файлы, matched-tail reserve, без allocator/growth/common S/F router, реальных/аварийных испытаний.',
'* [#53: S borrowed writeback folios и один CRC проход](https://github.com/manysuq/RoadNTFS/blob/0c61877909c810fd4c3357d2038cd31981c89f83/research/s-borrow-folios/README.md). Только ограниченный S с extent wave: existing WB ref+bit и единственный mutator, ожидающий WB, позволяют убрать отдельный staging 8388608→0 байт (плюс таблица CRC 4096 байт); для 16 МиБ убраны полный частный memcpy и повторное вычисление CRC payload, формат/все checksums/барьеры сохранены. 36 same-module clean прогонов обеих native раскладок/границ fsync; 7/12 пар быстрее в fsync, но не устойчивый elapsed: один fsync 138,91→170,70 и 139,81→110,64 мс, warm 297,18→301,68 и 299,81→263,49 (stock 153,54/157,56); per-MiB 154,96→126,11 и 175,74→158,01, байты/flush неизменны. CRC identity проверен на 2349 случайных страницах; два обычных concurrent sync_file_range/pwrite + partial overwrite теста, по 6 WB-wait observations, точное DATA, native ownership, допустимые целые исторические версии reserve, timestamps/bitmap/bystanders. Всего 38 workloads, 6148 pwrite, 322 fsync, 12 sync_file_range, 10 stock native readback и 6 byte-identical clean RoadNTFS remount; default old source; не квалификация физического носителя/аварий, не generic/WAL и не доказательство parity.',
'* [#52: чистая S completion wave и проверка cold transport](https://github.com/manysuq/RoadNTFS/blob/bd9b5523a9f9978ffa243f172336065037b45055/research/s-ordinary-wave/README.md). 36 неинструментированных обычных прогонов, две native раскладки (1/2 MFT-группы, 3/2 физических run у target/reserve), по три ротации S8/S8wave/stock, один fsync на 16 МиБ и fsync каждый МиБ. Wave улучшил fsync в 11/12 пар, но полное warm время не устойчиво: один fsync 341,50→317,76 и 367,98→429,43 мс (stock 172,77/233,92); per-MiB 620,26→362,56 и 459,78→303,28 (stock 204,46/231,61), часть разницы — шум TCG pwrite. 16444–16560 КиБ записано, байты и flush совпадают в каждой паре. Дополнительный exact cold checksum transport (18 прогонов) сохранил полный CRC и обязательные чтения, но устойчивого выигрыша нет: mount/open 331,21→322,87 и 382,23→355,00 мс; полные cold медианы хуже, opt-in. Все 54 прогона положительные, 6912 pwrites, 324 fsync; native DATA, runlist, SI, резерв, bitmap, bystanders, 12 stock readback и 6 byte-identical clean RoadNTFS remount. Нет аварийной/физической квалификации.',
'* [#51: профилирование S и одна широкая DATA wave](https://github.com/manysuq/RoadNTFS/blob/62c1a9e6aac7f83f2392868988f356df3cfb70c5/research/s-phase-profile/README.md). На 16 МиБ / один fsync, 4 вращения одного инструментированного бинарника, медианы S8→S8wave: полное тёплое время 405,51→306,77 мс (stock 169,90), fsync 209,19→143,96, DATA-фаза 117,40→58,43. 128 малых batch сменились двумя wave, 4096 страниц и 17 BIO; 16448 КиБ и 10 flush неизменны. Все четыре парных времени fsync улучшились; полный elapsed содержит показанный TCG-выброс pwrite, поэтому не весь выигрыш можно отнести к коду. Cold проверка полного файла остаётся ~268–277 мс. Все 16 обычных прогонов сверили полные native DATA, runlist, SI и bitmap, три отдельные stock remount прошли. Это диагностический результат, не квалификация физического диска, аварии или произвольного NTFS; wave opt-in.',
'* [#50: S-обмен с большим заранее выделенным резервом](https://github.com/manysuq/RoadNTFS/blob/5ed1e8c621acfd7038cb2473a9338cf99ef51ba9/research/s-wide-epoch/README.md). На одном и том же нативном 16-МиБ файле и одном 8-МиБ резерве, 128×128 КиБ и один fsync, четыре ротации: медианы S1/S8/F/ntfs3 404,83 / 392,75 / 885,16 / 185,21 мс. Лимит S 1→8 МиБ реально уменьшил 16 решений до 2 и 38 flush до 10; записано 16560 / 16448 / 32868 / 16392 КиБ соответственно. Парные S8/S1 0,863 / 1,307 / 1,088 / 0,851: устойчивого ускорения нет, больший staging оставлен opt-in. Контроль fsync каждый 1 МиБ даёт те же 16 решений при обеих ширинах. 20 matched запусков и две отдельные обычные чистые повторные проверки: полные DATA, нативные карты, SI, bitmap, stock ntfs3; после повторного no-edit RoadNTFS mount/unmount весь 128-МиБ образ неизменен. Не новый power-loss результат и не объединение отдельных S/F движков.',
'* [#49: исключение повторно заменённых DATA HOME](https://github.com/manysuq/RoadNTFS/blob/0ac94136c603c7490bc807dd5377b54d3a8166c1/research/native-home-elision/README.md). При 64×16 КиБ полный повтор области уменьшает исходящие записи 3076→2068 КиБ (−32,8%); половинное перекрытие — до 2572 КиБ (−16,4%), но все три парных замера времени регрессировали в этом профиле. Устойчивого ускорения нет. Поток 16 МиБ: F исходный 928,46 мс, с исключением 884,05, ntfs3 216,87 по медианам; 32868 / 32868 / 16392 КиБ и 6 / 6 / 2 flush. При 64 отдельных fsync RoadNTFS по-прежнему 130 flush против 65; неизменённые две границы публикации. 45 обычных прогонов, 3456 pwrite, 2313 fsync со сравнением DATA, bitmap и нативных mtime/ctime плюс четыре отдельные штатные проверки ntfs3 двух владельцев. Оптимизация opt-in; аварийное восстановление не проверено. Точное разложение байтов показывает необходимость другой архитектуры для уменьшения дублирования неперекрывающихся DATA.',
'* [#48: одна проверка владения MFT за mount](https://github.com/manysuq/RoadNTFS/blob/fe570f9d12b177bf3e66c3bb4884a6939c2d1ccd/research/native-owner-cert/README.md). Шесть фиксированных файлов, 12×16 КиБ pwrite+fsync и штатное закрытие, медианы трёх QEMU TCG запусков. При 280 записях MFT: старый F 87,79 мс, сертификат 85,22, ntfs3 47,07; при 1112: 118,68 → 89,47 против 51,52 мс у ntfs3. На большом профиле сама проверка 29,41 → 7,49 мс; парные отношения полного времени 0,694 / 1,090 / 0,670. Объём записи и flush не изменились (580 КиБ / 26 против 288 КиБ / 13 у ntfs3). По два чистых цикла нового и резервного пути со сверкой настоящих mtime/ctime и чтением штатным ntfs3; **не** новый результат по потоковой записи или аварийному восстановлению.',
'* В ночных ветках успешный обычный fsync, штатное закрытие и чтение после холодного монтирования подтверждены только на зарегистрированных тестовых томах. Штатный Linux ntfs3 читал полные ожидаемые файлы. В отдельных ветках независимая проверка сверяла весь 128-МиБ образ. Это **не** гарантия после пропадания питания, не квалификация реального SSD, Windows или произвольного NTFS-тома.',
'* Историческая квалификация отдельного протокола: [машиночитаемый протокол прежнего typed split](https://github.com/manysuq/RoadNTFS/blob/ac1ec3bc0a86e9107beaf52f339664854383d9dd/research/power-cut/typed-split-verified.json). Она не переносится автоматически на ночные форматы. Новый независимый power-loss тест здесь не заявляется.',
'* Строгий cold читает и проверяет все 16 МиБ до открытия. On-touch меняет **момент обнаружения**: проверяет страницу перед первым чтением или заменой, затем сверяет весь файл в отдельном строгом проходе. Поэтому ускорение открытия не считается ускорением записи.',
'* Два одновременно записываемых файла: в #42 были подтверждены 23–24 совместных публикации из 24; число flush упало с 192 до 96–100. Но парное время выросло относительно **того же RoadNTFS** без групп 1,779 / 1,419 / 1,194×. Это полезный механизм, не ускорение.',
'* Автоматический выбор #34 разделяет решения S (изменить размещение) и F (сохранить размещение, записать DATA через журнал). Последовательность 15S→8F→4S действительно выполнена; в версии с отдельным layout generation F больше не переписывает неизменные FILE. Частичные записи через реальные фрагменты при разных LCN прошли [на dc7d9cc](https://github.com/manysuq/RoadNTFS/blob/dc7d9cc1d6a24e7cc83e8a5ad2807ce861c5cdf0/research/compact-joint-fragmented/README.md).',
'* **Ограничение POSIX/NTFS, измерено:** в #39 после двух pwrite+fsync при сдвиге гостевых часов на 600 с mtime/ctime не сменились ни в fstat, ни в настоящем атрибуте $STANDARD_INFORMATION после закрытия и чтения stock ntfs3; в контрольной группе ntfs3 оба времени сменились. DATA совпали. Таким образом, сопоставляем время обработки DATA, а не идентичную файловую семантику. [Независимый журнал наблюдений](https://github.com/manysuq/RoadNTFS/blob/25bddc3efb00559fbe6976a37599983c0ca3ad53/research/ownership-write-times/ordinary.json).',
'* Девять гостевых запусков на каждый из двух профилей общей матрицы используют одинаковые нативные DATA, размещение, $Bitmap и обе предварительно выделенные служебные области. Для F перед таймером штатный ntfs3 переименовал один резерв в его служебное имя, а RoadNTFS инициализировал пустой журнал. S и F здесь **две сборки**, с разными гарантиями на рабочем пути. Это не скорость уже сорганизованного автоматического гибрида.',
'* [#47: шесть native inode](https://github.com/manysuq/RoadNTFS/blob/d43b7da88f802ab9c711ce06db1e41f4134ec076/research/mount-owner-clocks/README.md): до двух владельцев в одной публикации, а не только два файла за весь mount. На шести файлах 32 успешные записи и fsync, 16 парных публикаций; native значения каждого после обоих чистых закрытий проверены. Отдельная серия оконной проверки полного MFT не меняет гарантий.',
'* В [#47](https://github.com/manysuq/RoadNTFS/blob/d2d4fb34d9c3842d5d2cc3205a433222dd5fbb38/research/cohort-native-times/README.md) F с полным DATA WAL устойчиво сохранил оба нативных времени при **обычном** закрытии. Два inode в одной или разных 4-КиБ MFT-страницах, 24 завершённых pwrite/fsync, 4 отдельных штатных чтения обоих файлов и времён. Три замера нового пути по одному inode приведены отдельно; после нештатного прерывания работа не квалифицирована. Аналогично для измеренного S с native SI см. #46.',
'* В отдельной S-сборке [#43](https://github.com/manysuq/RoadNTFS/blob/d3fa7b29a98efe6127f07649bffb3355dd0573a7/research/ownership-content-time/clock-order.json) обе метки **исправлены**: реальный pwrite → fstat → fsync → чистое закрытие → нативный SI и чтение штатным ntfs3. Проверка с обратным переводом часов и разбивкой большой записи подтвердила выбор по порядку pwrite, а не по максимальному времени. Прежние серии DATA-only не превращаются в замеры исправленной версии.',
'* В #45 64 отдельные записи дают 130 flush вместо 256; при двух синхронных авторах 50 вместо 96. Для одного файла медиана парного pipeline/inline 0,793×, для двух 0,978×. С контролем ntfs3 это разные профили, не единый выигрыш.',
'* Хороший результат #29 относится к перечитыванию всех 16 МиБ **после каждой** записи: 128 МиБ проверенных чтений, лишь 128 КиБ записи. По нему нельзя заявлять равенство скорости записи. Полноценная поддержка произвольных файлов, роста/аллокатора и native timestamps также не следует из тестов перезаписи фиксированного DATA.',
'','Скрипт update.py читает указанные Git-объекты и обновляет только эту таблицу; не запускает ВМ и не использует сеть. При свежем клоне нужно предварительно получить соответствующие ветки черновиков.']
(here/'README.md').write_text('\n'.join(out)+'\n')
