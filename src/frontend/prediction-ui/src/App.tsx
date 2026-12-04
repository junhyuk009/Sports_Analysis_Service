import { useEffect, useRef, useState } from 'react'

type Team={name:string;modelName:string;color:string;short:string;rank:string|number|null;record?:{won:number|string|null;drawn:number|string|null;lost:number|string|null};detailsUrl?:string;form:string;goals:string;conceded:string;image?:string}
type Fixture={id:string;home:number;away:number;date:string;time:string;win:number;draw:number;venue:string}
type SavedVote={result:string;points:number;isSettled:boolean}
type Prediction={percentages:{home_win:number;draw:number;away_win:number};points:{home_win:number|null;draw:number|null;away_win:number|null}}
const dayKey=(d:Date)=>`${d.getFullYear()}-${String(d.getMonth()+1).padStart(2,'0')}-${String(d.getDate()).padStart(2,'0')}`
const voteToken=new URLSearchParams(window.location.hash.slice(1)).get('vote_token')
async function read<T,>(path:string,body?:unknown,signal?:AbortSignal):Promise<T>{
  const r=await fetch(path,{method:body===undefined?'GET':'POST',headers:{...(body===undefined?{}:{'Content-Type':'application/json'}),...(voteToken?{Authorization:'Bearer '+voteToken}:{})},body:body===undefined?undefined:JSON.stringify(body),signal});
  const text=await r.text();let d:any;
  try{d=JSON.parse(text)}catch{throw Error(`서버 응답 오류 (HTTP ${r.status}, ${path}). 백엔드 로그와 DB 설정을 확인해주세요.`)}
  if(!r.ok)throw Error(typeof d.detail==='string'?d.detail:`요청 처리 오류 (HTTP ${r.status}, ${path})`);
  return d;
}
const weekdays = ['일', '월', '화', '수', '목', '금', '토']
function Badge({ team, large = false }: { team: Team; large?: boolean }) {
  if(team.image)return <img alt="" src={team.image} className={large ? "h-12 w-10 shrink-0 object-contain" : "h-5 w-4 shrink-0 object-contain"}/>
  return <svg aria-hidden="true" viewBox="0 0 40 48" className={large ? 'h-12 w-10 shrink-0' : 'h-5 w-4 shrink-0'}>
    <path d="M3 5 20 1 37 5v21c0 10-10 17-17 21C13 43 3 36 3 26Z" fill={team.color} stroke="white" strokeWidth="2" />
    <path d="M10 11h20M10 34h20" stroke="white" strokeWidth="2" />
    <text x="20" y="27" textAnchor="middle" fill="white" fontSize="11" fontWeight="800">{team.short}</text>
  </svg>
}
function TeamName({team}:{team:Team}){return team.detailsUrl?<a href={team.detailsUrl} onClick={event=>{if(window.parent!==window){event.preventDefault();const teamId=new URL(team.detailsUrl!,window.location.href).searchParams.get("team_id");if(teamId)window.parent.postMessage({type:"prediction:team",teamId},new URL(team.detailsUrl!,window.location.href).origin)}}} className="underline-offset-4 hover:underline" aria-label={`${team.name} 팀 상세 정보`}>{team.name}</a>:<span>{team.name}</span>}
function CalendarIcon() {
  return <svg aria-hidden="true" width="21" height="21" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.6"><rect x="3" y="5" width="18" height="16" rx="2" /><path d="M7 2v6m10-6v6M3 11h18" /></svg>
}

function SeasonRecord({team}:{team:Team}) {
  const record=team.record
  return <p className="mt-1 text-xs text-[#a7b5bd]"><span className="font-bold text-[#ff6b70]">{team.rank ? `${team.rank}위` : '순위 정보 없음'}</span>{record&&<> · {record.won??'—'}승 {record.drawn??'—'}무 {record.lost??'—'}패</>}</p>
}

function FormBadges({team}:{team:Team}) {
  const results=team.form.split(' ').filter(result=>['승','무','패'].includes(result))
  return <div className="flex flex-wrap items-center justify-center gap-1 py-1" aria-label={`${team.name} 최근 EPL 경기 결과, 오래된 경기부터 최신 순서`}>
    {results.length ? results.map((result,index)=><span key={index} title={`${index===results.length-1?'최신 경기 · ':''}${result}`} className={`relative inline-flex h-6 w-6 shrink-0 items-center justify-center rounded border text-xs font-bold ${result==='승'?'border-[#38e879] bg-[#38e879]/10 text-[#38e879]':result==='패'?'border-[#5693ff] bg-[#5693ff]/10 text-[#75a7ff]':'border-[#8c9ba5] bg-[#8c9ba5]/10 text-[#c0cbd1]'}`}>{result}{index===results.length-1&&<span aria-hidden="true" className="absolute -right-1 -top-1 h-1.5 w-1.5 rounded-full bg-[#ff626a]"/>}</span>):<span className="text-xs text-[#a7b5bd]">기록 없음</span>}
  </div>
}

export default function App() {
  const [recentFormError,setRecentFormError]=useState('')
  const [date, setDate] = useState(new Date())
  const [month, setMonth] = useState(new Date())
  const [calendarOpen, setCalendarOpen] = useState(false)
  const [selected, setSelected] = useState(0)
  const trigger = useRef<HTMLButtonElement>(null)
  const calendar = useRef<HTMLDivElement>(null)
  const [teams,setTeams]=useState<Team[]>([]),[allFixtures,setAllFixtures]=useState<Fixture[]>([]),[ranking,setRanking]=useState<string[][]>([]),[error,setError]=useState(''),[loading,setLoading]=useState(true),[refreshing,setRefreshing]=useState(false),[prediction,setPrediction]=useState<Prediction|null>(null),[predicting,setPredicting]=useState(false)
  const [votes,setVotes]=useState<Record<string,SavedVote>>({}),[saving,setSaving]=useState<string|null>(null),[voteNotice,setVoteNotice]=useState('')
  useEffect(()=>{if(voteToken)read<{votes:Record<string,SavedVote>}>('/api/ui/votes').then(d=>setVotes(d.votes)).catch(e=>setVoteNotice(e.message))},[])
  const [drafts,setDrafts]=useState<Record<string,string>>({})
  const chooseVote=(fixture:Fixture,result:string)=>{setVoteNotice('');setDrafts(d=>{const next={...d};if(votes[fixture.id]?.result===result)delete next[fixture.id];else next[fixture.id]=result;return next})}
  const saveVotes=async()=>{if(!voteToken){setVoteNotice('로그인한 사용자만 저장할 수 있습니다.');return}setSaving('batch');setVoteNotice('');try{const d=await read<{votes:Record<string,SavedVote>}>('/api/ui/votes/batch',{votes:Object.entries(drafts).map(([match_id,result])=>({match_id,result}))});setVotes(v=>({...v,...d.votes}));setDrafts({});setVoteNotice('선택한 승무패와 예상 포인트를 DB에 저장했습니다.')}catch(e){setVoteNotice((e as Error).message)}finally{setSaving(null)}}
  const convert=(rows:any[],list:Team[])=>rows.map(r=>({...r,home:list.findIndex(t=>t.modelName===r.homeName),away:list.findIndex(t=>t.modelName===r.awayName)})).filter(r=>r.home>=0&&r.away>=0)
  useEffect(()=>{const controller=new AbortController();read<any>('/api/ui/data',undefined,controller.signal).then(d=>{setTeams(d.teams);setRanking(d.ranking);setRecentFormError(d.recentFormError||'');const rows=convert(d.fixtures,d.teams);setAllFixtures(rows);if(rows.length)setDate(new Date(rows[0].date+'T12:00:00'));if(!d.dbAvailable)setError('DB 연결을 확인해주세요.');}).catch(e=>{if(e.name!=='AbortError')setError(e.message)}).finally(()=>setLoading(false));return()=>controller.abort()},[])
  const fixtures=allFixtures.filter(f=>f.date===dayKey(date))
  const hasMatches=fixtures.length>0
  const match=fixtures[Math.min(selected,fixtures.length-1)]??{id:'',home:0,away:1,date:dayKey(date),time:'',win:0,draw:0,venue:''}
  const home=teams[match.home],away=teams[match.away]
  useEffect(()=>{
    if(!hasMatches||!home||!away)return
    const controller=new AbortController();setRecentFormError('')
    read<{teams:Record<string,Partial<Team>>}>('/api/ui/recent?'+new URLSearchParams({home:home.modelName,away:away.modelName}),undefined,controller.signal)
      .then(data=>{if(!controller.signal.aborted)setTeams(list=>list.map(team=>({...team,...data.teams[team.modelName]})))})
      .catch(e=>{if(e.name!=='AbortError')setRecentFormError(e.message)})
    return()=>controller.abort()
  },[home?.modelName,away?.modelName,hasMatches])
  useEffect(()=>{
    setPrediction(null);setError('');
    if(!hasMatches||!home||!away){setPredicting(false);return}
    const controller=new AbortController();setPredicting(true)
    read<Prediction>('/api/model/predict',{home_team:home.modelName,away_team:away.modelName,date:match.date},controller.signal)
      .then(r=>{if(!controller.signal.aborted)setPrediction(r)})
      .catch(e=>{if(e.name!=='AbortError')setError(e.message)})
      .finally(()=>{if(!controller.signal.aborted)setPredicting(false)})
    return()=>controller.abort()
  },[match.id,match.date,home?.modelName,away?.modelName,hasMatches])
  const refresh=async()=>{setRefreshing(true);setError('');try{const d=await read<any>('/api/ui/refresh',{});const rows=convert(d.fixtures,teams);setAllFixtures(rows);setSelected(0);if(rows.length)setDate(new Date(rows[0].date+'T12:00:00'));else setError('향후 14일에 예측 가능한 경기가 없습니다.')}catch(e){setError((e as Error).message)}finally{setRefreshing(false)}}
  const win=prediction?.percentages.home_win??0,draw=prediction?.percentages.draw??0,lose=prediction?.percentages.away_win??0
  const closeCalendar = () => { setCalendarOpen(false); trigger.current?.focus() }
  useEffect(() => {
    if (!calendarOpen) return
    calendar.current?.querySelector<HTMLButtonElement>('[data-selected="true"]')?.focus()
    const dismiss = (event: MouseEvent) => {
      if (!calendar.current?.contains(event.target as Node) && !trigger.current?.contains(event.target as Node)) setCalendarOpen(false)
    }
    document.addEventListener('mousedown', dismiss)
    return () => document.removeEventListener('mousedown', dismiss)
  }, [calendarOpen])
  const openCalendar = () => { setMonth(new Date(date.getFullYear(), date.getMonth(), 1)); setCalendarOpen(true) }
  const formattedDate = `${date.getFullYear()}. ${String(date.getMonth() + 1).padStart(2, '0')}. ${String(date.getDate()).padStart(2, '0')}. (${weekdays[date.getDay()]})`
  const offset = new Date(month.getFullYear(), month.getMonth(), 1).getDay()
  const days = new Date(month.getFullYear(), month.getMonth() + 1, 0).getDate()

  return <main className="min-h-screen w-full bg-[#0c1115] px-4 py-7 text-[#edf2f3] sm:px-6">
    <header className="mb-7 flex flex-wrap items-start justify-between gap-4">
      <div><h1 className="text-[45px] font-extrabold tracking-tight">AI 승부 예측</h1><p className="mt-2 text-sm text-[#a7b5bd]">경기 일정을 확인하고, AI 분석으로 다음 승리를 예측해 보세요.</p></div>
    </header>
    {voteNotice&&<p role="status" className="mb-4 rounded-lg bg-[#223126] p-3 text-sm text-[#c5ff59]">{voteNotice}</p>}
    {error&&<p role="alert" className="mb-4 rounded-lg bg-red-50 p-4 text-sm text-red-700">{error}</p>}
    <button onClick={refresh} disabled={refreshing||loading} className="mb-5 rounded-lg bg-[#222d35] px-4 py-3 text-sm font-semibold text-[#c5ff59] disabled:opacity-50">{refreshing?'일정 조회 중…':'최신 경기 일정 불러오기'}</button>
    {recentFormError&&<p role="status" className="mb-4 rounded-lg bg-[#223126] p-4 text-sm text-[#c5ff59]">{recentFormError}</p>}
    {loading&&<p role="status" className="mb-5">화면 데이터를 불러오고 있습니다.</p>}
    <div className="grid items-start gap-6 lg:grid-cols-[minmax(0,2fr)_minmax(300px,1fr)]">
      <div className="flex min-w-0 flex-col gap-5">
        <section className="min-h-[165px] rounded-2xl bg-[#171f26] px-6 py-5 text-white" aria-label="주요 경기">
          {hasMatches ? <><div className="flex flex-wrap gap-x-12 gap-y-2 border-b border-white/15 pb-4 text-xs text-[#a7b5bd]"><span className="font-semibold tracking-wide">PREMIER LEAGUE</span><span>프리미어리그 · {match.date} {match.time} · {match.venue || "경기 전"}</span></div>
            <div className="mt-6 flex items-center justify-between gap-2"><div className="flex items-center gap-3"><Badge team={home} large /><div><h2 className="text-xl font-bold sm:text-2xl"><TeamName team={home}/></h2><p className="mt-1 text-xs text-[#a7b5bd]">홈</p></div></div><div className="text-center"><p className="text-xl font-bold text-[#a7b5bd]">VS</p><span className="mt-3 block rounded-full bg-[#2a3630] px-5 py-1 text-xs">경기 전</span></div><div className="flex items-center gap-3"><Badge team={away} large /><div><h2 className="text-xl font-bold sm:text-2xl"><TeamName team={away}/></h2><p className="mt-1 text-xs text-[#a7b5bd]">원정</p></div></div></div></>
            : <><p className="text-xs font-semibold text-[#a7b5bd]">MATCH DAY</p><h2 className="mt-4 text-[25.3px] font-bold">날짜를 바꿔 다음 경기를 찾아보세요</h2><p className="mt-5 text-sm text-[#a7b5bd]">경기가 있는 날에는 AI 승부 예측과 분석을 확인할 수 있어요.</p></>}
        </section>
        <section className="rounded-2xl bg-[#171f26] p-4 sm:p-6" aria-label="경기 일정">
          <div className="flex flex-wrap items-center justify-between gap-3"><div className="flex items-center gap-5"><h2 className="text-xl font-bold">경기 일정</h2><button type="button" onClick={()=>void saveVotes()} disabled={saving!==null||Object.keys(drafts).length===0} className="rounded-lg bg-[#c5ff59] px-4 py-2 text-sm font-bold text-[#11180c] disabled:opacity-40">{saving!==null?"저장 중…":`저장${Object.keys(drafts).length ? ` (${Object.keys(drafts).length})` : ""}`}</button>{hasMatches && <span className="text-sm text-[#a7b5bd]">총 {fixtures.length}경기</span>}</div>
            <div className="relative">
              <button ref={trigger} onClick={() => calendarOpen ? closeCalendar() : openCalendar()} aria-expanded={calendarOpen} aria-haspopup="dialog" className="flex min-h-11 w-[267px] max-w-full items-center gap-3 rounded-xl bg-[#222d35] px-4 text-sm font-medium text-[#c5ff59]"><CalendarIcon />{formattedDate}<span className="ml-auto text-xs">∨</span></button>
              {calendarOpen && <div ref={calendar} role="dialog" aria-label="경기 날짜 선택" onKeyDown={e => { if (e.key === 'Escape') closeCalendar() }} className="absolute right-0 top-[52px] z-20 w-[310px] max-w-[calc(100vw-48px)] rounded-2xl border border-[#334039] bg-[#171f26] p-4 shadow-xl">
                <div className="mb-2 flex items-center justify-between"><button aria-label="이전 달" onClick={() => setMonth(new Date(month.getFullYear(), month.getMonth() - 1, 1))} className="h-11 w-11 rounded-lg hover:bg-[#2b3931]">‹</button><h3 className="font-bold">{month.getFullYear()}년 {month.getMonth() + 1}월</h3><button aria-label="다음 달" onClick={() => setMonth(new Date(month.getFullYear(), month.getMonth() + 1, 1))} className="h-11 w-11 rounded-lg hover:bg-[#2b3931]">›</button></div>
                <div className="grid grid-cols-7 text-center">{weekdays.map(day => <span key={day} className="py-2 text-xs text-[#a7b5bd]">{day}</span>)}
                  {Array.from({ length: offset }, (_, i) => <span key={`blank-${i}`} />)}
                  {Array.from({ length: days }, (_, i) => {
                    const day = i + 1
                    const isSelected = date.getFullYear() === month.getFullYear() && date.getMonth() === month.getMonth() && date.getDate() === day
                    const isMatch = allFixtures.some(f=>f.date===dayKey(new Date(month.getFullYear(),month.getMonth(),day)))
                    return <button key={day} data-selected={isSelected} aria-pressed={isSelected} aria-label={`${month.getMonth() + 1}월 ${day}일${isMatch ? ', 경기 있음' : ', 경기 없음'}`} onClick={() => { setDate(new Date(month.getFullYear(), month.getMonth(), day)); setSelected(0); closeCalendar() }} className={`relative min-h-11 rounded-lg text-sm ${isSelected ? 'bg-[#c5ff59] font-bold text-[#11180c]' : 'hover:bg-[#2b3931]'}`}>{day}{isMatch && <span className={`absolute bottom-1 left-1/2 h-1 w-1 -translate-x-1/2 rounded-full ${isSelected ? 'bg-[#11180c]' : 'bg-[#c5ff59]'}`} />}</button>
                  })}
                </div><div className="mt-3 flex items-center justify-between border-t border-[#303c43] pt-3"><span className="flex items-center gap-2 text-xs text-[#a7b5bd]"><span className="h-1.5 w-1.5 rounded-full bg-[#c5ff59]" />경기 있는 날</span><button onClick={() => {if(allFixtures.length){const d=new Date(allFixtures[0].date+'T12:00:00');setDate(d);setMonth(d);setSelected(0)}else closeCalendar()}} className="min-h-11 px-2 text-xs font-medium text-[#c5ff59]">다음 경기일 보기</button></div>
              </div>}
            </div>
          </div>
          {hasMatches ? <div className="mt-5 grid grid-cols-2 gap-3 sm:grid-cols-4">{fixtures.map((fixture, i) => <div key={fixture.id} role="button" tabIndex={0} aria-pressed={selected === i} onKeyDown={e=>{if(e.target===e.currentTarget&&(e.key==="Enter"||e.key===" ")){e.preventDefault();setSelected(i)}}} onClick={() => setSelected(i)} className={`min-w-0 rounded-lg border p-3 text-left ${selected === i ? 'border-[#c5ff59] bg-[#273529]' : 'border-[#334039] hover:bg-[#222d35]'}`}><div className="mb-2 flex flex-wrap items-center justify-between gap-2"><span className="text-xs font-medium text-[#c5ff59]">{fixture.time} 예정</span><div className="flex gap-1">{(['HOME_WIN','DRAW','AWAY_WIN'] as const).map((result,k)=><button type="button" key={result} aria-label={`${teams[fixture.home].name} 대 ${teams[fixture.away].name} ${['홈승','무승부','원정승'][k]} 투표`} aria-pressed={(drafts[fixture.id]??votes[fixture.id]?.result)===result} disabled={saving!==null} onClick={e=>{e.stopPropagation();setSelected(i);chooseVote(fixture,result)}} className={`rounded px-2 py-1 text-xs font-bold disabled:opacity-50 ${(drafts[fixture.id]??votes[fixture.id]?.result)===result?'bg-[#c5ff59] text-[#11180c]':'bg-[#334039] text-white'}`}>{['승','무','패'][k]}</button>)}</div></div>{[fixture.home, fixture.away].map((team, j) => <div key={team} className={`mt-1.5 flex items-center gap-1.5 text-xs ${j === 0 ? 'font-bold' : ''}`}><Badge team={teams[team]} /><span>{teams[team].name}</span></div>)}{drafts[fixture.id]?<p className="mt-2 text-xs text-[#c5ff59]">선택됨 · 저장 버튼을 눌러주세요</p>:votes[fixture.id]&&<p className="mt-2 text-xs text-[#c5ff59]">저장됨 · {votes[fixture.id].isSettled ? "획득" : "예상"} {votes[fixture.id].points}점</p>}</div>)}</div>
            : <><p className="mt-6 text-sm text-[#a7b5bd]">조회 결과 0경기</p><div className="flex min-h-[218px] flex-col items-center justify-center text-center"><h3 className="mt-8 text-[24.2px] font-bold">예정된 경기가 없습니다</h3><p className="mt-4 text-sm text-[#a7b5bd]">다른 날짜를 선택해 경기 일정을 확인해 주세요.</p><button onClick={openCalendar} className="mt-7 min-h-11 rounded-lg bg-[#c5ff59] px-9 text-sm font-semibold text-[#11180c] hover:bg-[#d4ff86]">다른 날짜 선택</button></div></>}
        </section>
        <section className="min-h-[258px] rounded-2xl bg-[#171f26] p-6" aria-live="polite">
          {hasMatches ? <><div className="flex items-center justify-between"><h2 className="text-xl font-bold">경기 전 승리 예측</h2></div><p className="mt-2 text-sm text-[#a7b5bd]">{home.name} vs {away.name}</p>
            {!prediction&&<p className="mt-5 text-sm text-[#a7b5bd]">{predicting ? "경기 예측을 계산하고 있습니다…" : "예측 결과를 불러오지 못했습니다."}</p>}
            {prediction&&<><div className="mt-6 flex h-3.5 gap-0.5 overflow-hidden rounded-md" aria-label={`${home.name} ${win}%, 무승부 ${draw}%, ${away.name} ${lose}%`}><div style={{ width: `${win}%` }} className="rounded-r-md bg-[#c5ff59]" /><div style={{ width: `${draw}%` }} className="bg-[#75877c]" /><div style={{ width: `${lose}%` }} className="rounded-l-md bg-[#405d53]" /></div>
            <div className="mt-2 flex justify-between gap-2 text-xs"><span className="font-bold text-[#c5ff59]">{home.name} {win}%</span><span className="text-[#a7b5bd]">무승부 {draw}%</span><span className="font-bold text-[#c5ff59]">{away.name} {lose}%</span></div>
            <div className="mt-4 grid grid-cols-3 gap-2 text-center text-xs">{(['home_win','draw','away_win'] as const).map((k,i)=><div key={k} className="rounded-lg bg-[#222d35] px-2 py-3"><p>{['홈승','무승부','원정승'][i]} 예상 포인트</p><b className="mt-1 block text-lg">{prediction.points[k]===null?'계산 불가':`${prediction.points[k]}점`}</b></div>)}</div></>}
            <div className="mt-5 grid grid-cols-[1fr_90px_1fr] gap-y-3 border-t border-[#303c43] pt-4 text-center text-sm">
              <div><div className="flex items-center justify-center gap-2"><Badge team={home}/><h3 className="text-lg font-bold"><TeamName team={home}/></h3></div><SeasonRecord team={home}/></div><span className="self-center font-bold text-[#a7b5bd]">VS</span><div><div className="flex items-center justify-center gap-2"><Badge team={away}/><h3 className="text-lg font-bold"><TeamName team={away}/></h3></div><SeasonRecord team={away}/></div>
              <FormBadges team={home}/><span title="EPL 종료 경기 최대 5개 · 왼쪽이 오래된 경기, 오른쪽이 최신 경기 · 평균 득실점도 같은 경기 기준" className="mt-2 text-xs text-[#a7b5bd]">최근 EPL 5경기</span><FormBadges team={away}/>
              <span>{home.goals}</span><span className="text-xs text-[#a7b5bd]">평균 득점</span><span>{away.goals}</span>
              <span>{home.conceded}</span><span className="text-xs text-[#a7b5bd]">평균 실점</span><span>{away.conceded}</span>
            </div></> : <><h2 className="text-xl font-bold">AI 분석 안내</h2><h3 className="mt-7 text-base font-semibold">경기가 예정된 날짜를 선택하면</h3><p className="mt-2 text-sm text-[#a7b5bd]">승무패 확률과 팀별 최근 경기 기록이 여기에 표시됩니다.</p><p className="mt-8 rounded-lg bg-[#222d35] px-4 py-3 text-xs text-[#a7b5bd]">최신 경기 일정 불러오기를 누르면 실제 예정 경기를 조회합니다.</p></>}
        </section>
      </div>
      <aside className="flex flex-col gap-5">
        <section className="rounded-2xl bg-[#171f26] px-6 py-5"><h2 className="text-[24.2px] font-bold">포인트 랭킹</h2><p className="mt-2 text-sm text-[#a7b5bd]">승부예측에 참여하고 순위를 높여보세요</p><div className="mt-4 flex justify-between rounded-lg bg-[#273529] px-3 py-3 text-xs"><span className="text-[#c5ff59]">누적 포인트</span></div>
          <div className="mt-5 grid grid-cols-[40px_1fr_72px] px-1 pb-3 text-xs text-[#a7b5bd]"><span>등수</span><span>닉네임</span><span className="text-right">포인트</span></div>
          {ranking.length===0&&<p className="py-8 text-center text-sm text-[#a7b5bd]">아직 지급된 포인트 기록이 없습니다.</p>}<ol>{ranking.map(([name, points], i) => <li key={name} className={`grid min-h-12 grid-cols-[40px_1fr_78px] items-center px-2 text-sm ${i === 0 ? '-mx-2 rounded-lg bg-[#273529]' : 'border-b border-[#29353c] last:border-0'}`}><span className={`font-bold ${i === 0 ? 'text-[#c5ff59]' : i < 3 ? 'text-[#c5ff59]' : 'text-[#a7b5bd]'}`}>{i + 1}</span><span className={i < 3 ? 'font-bold' : ''}>{name}</span><span className="text-right text-xs font-bold">{points} P</span></li>)}</ol>
          <p className="mt-6 rounded-lg bg-[#222d35] px-3 py-3 text-center text-xs text-[#a7b5bd]">실제 지급된 누적 포인트 기준입니다</p>
        </section>
        <section className="rounded-2xl bg-[#223126] p-6"><h2 className="text-sm font-bold text-[#c5ff59]">예측은 가볍게, 분석은 꼼꼼하게</h2><p className="mt-3 text-xs leading-6 text-[#a7b5bd]">달력에서 날짜를 선택해 경기 일정을 확인하세요.<br />AI 승률은 경기 전 기록을 기반으로 한 참고 정보입니다.</p></section>
      </aside>
    </div>
  </main>
}
