import { useCallback, useEffect, useRef, useState } from 'react'

type Team={name:string;modelName:string;color:string;short:string;rank:string|number|null;record?:{won:number|string|null;drawn:number|string|null;lost:number|string|null};detailsUrl?:string;form:string;goals:string;conceded:string;image?:string}
type Fixture={id:string;closed?:boolean;status?:string;score?:string;home:number;away:number;date:string;time:string;win:number;draw:number;venue:string}
type SavedVote={result:string;points:number;isSettled:boolean;isCorrect?:boolean|null}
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
function TeamName({team}:{team:Team}){return team.detailsUrl?<a href={team.detailsUrl} onClick={event=>{if(window.parent!==window){event.preventDefault();const teamId=new URL(team.detailsUrl!,window.location.href).searchParams.get("team_id");if(teamId)window.parent.postMessage({type:"prediction:team",teamId},'*')}}} className="underline-offset-4 hover:underline" aria-label={`${team.name} 팀 상세 정보`}>{team.name}</a>:<span>{team.name}</span>}
function CalendarIcon() {
  return <svg aria-hidden="true" width="21" height="21" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.6"><rect x="3" y="5" width="18" height="16" rx="2" /><path d="M7 2v6m10-6v6M3 11h18" /></svg>
}

function SeasonRecord({team}:{team:Team}) {
  const record=team.record
  return <p className="mt-1 text-[13.068px] text-[#a7b5bd]"><span className="font-bold text-[#ff6b70]">{team.rank ? `${team.rank}위` : '순위 정보 없음'}</span>{record&&<> · {record.won??'—'}승 {record.drawn??'—'}무 {record.lost??'—'}패</>}</p>
}

function FormBadges({team}:{team:Team}) {
  const results=team.form.split(' ').filter(result=>['승','무','패'].includes(result))
  return <div className="flex flex-wrap items-center justify-center gap-1 py-1" aria-label={`${team.name} 최근 EPL 경기 결과, 오래된 경기부터 최신 순서`}>
    {results.length ? results.map((result,index)=><span key={index} title={`${index===results.length-1?'최신 경기 · ':''}${result}`} className={`relative inline-flex h-6 w-6 shrink-0 items-center justify-center rounded border text-[13.068px] font-bold ${result==='승'?'border-[#38e879] bg-[#38e879]/10 text-[#38e879]':result==='패'?'border-[#5693ff] bg-[#5693ff]/10 text-[#75a7ff]':'border-[#8c9ba5] bg-[#8c9ba5]/10 text-[#c0cbd1]'}`}>{result}{index===results.length-1&&<span aria-hidden="true" className="absolute -right-1 -top-1 h-1.5 w-1.5 rounded-full bg-[#ff626a]"/>}</span>):<span className="text-[13.068px] text-[#a7b5bd]">기록 없음</span>}
  </div>
}

function FixtureVoteCard({fixture,home,away,value,pending,saved,disabled,selected,onPick,onOpen,onReward}:{fixture:Fixture;home:Team;away:Team;value?:string;pending:boolean;saved?:SavedVote;disabled:boolean;selected:boolean;onPick:(value:string)=>void;onOpen:()=>void;onReward:(id:string,result:string,points:number|null)=>void}) {
  const [points,setPoints]=useState<Prediction['points']|null>(null)
  const [percentages,setPercentages]=useState<Prediction['percentages']|null>(null)
  useEffect(()=>{
    const controller=new AbortController()
    setPoints(null)
    setPercentages(null)
    read<Prediction>('/api/model/predict',{home_team:home.modelName,away_team:away.modelName,date:fixture.date},controller.signal)
      .then(data=>{if(!controller.signal.aborted){setPoints(data.points);setPercentages(data.percentages)}})
      .catch(()=>{})
    return()=>controller.abort()
  },[fixture.id,fixture.date,home.modelName,away.modelName,fixture.closed])
  const reward=!pending&&saved?saved.points:value&&points?points[value==='HOME_WIN'?'home_win':value==='AWAY_WIN'?'away_win':'draw']:null
  const finalScore=fixture.status==='FINISHED'?fixture.score?.match(/^\s*(\d+)\s*[-:]\s*(\d+)\s*$/):null
  const actualResult=finalScore?Number(finalScore[1])>Number(finalScore[2])?'HOME_WIN':Number(finalScore[1])<Number(finalScore[2])?'AWAY_WIN':'DRAW':null
  useEffect(()=>{if(value)onReward(fixture.id,value,reward)},[fixture.id,value,reward,onReward])
  return <article tabIndex={0} aria-label={`${home.name} 대 ${away.name} 경기 예측 보기`} onClick={event=>{if(!(event.target as HTMLElement).closest('button'))onOpen()}} onKeyDown={event=>{if(event.target===event.currentTarget&&(event.key==='Enter'||event.key===' ')){event.preventDefault();onOpen()}}} className={`flex min-w-0 cursor-pointer flex-col rounded-xl border bg-[#171f26] p-3 transition-colors hover:border-[#9db3c1] focus-visible:outline focus-visible:outline-2 focus-visible:outline-[#c5ff59] ${selected?'border-[#70828c]':'border-[#3b4b55]'}`}>
    <div className="flex items-center justify-between gap-1 pb-2">
      <button type="button" onClick={onOpen} className="text-left text-[11px] text-[#9db3c1]"><strong className="mr-1 text-xs text-[#edf2f3]">{fixture.time}</strong>{finalScore?actualResult==='DRAW'?`${home.name} ${finalScore[1]}:${finalScore[2]} ${away.name} 무승부`:actualResult==='HOME_WIN'?`${home.name} ${finalScore[1]}:${finalScore[2]} 승 (${away.name})`:`${away.name} ${finalScore[2]}:${finalScore[1]} 승 (${home.name})`:fixture.closed?'투표 마감':'경기 예정'}</button>
      <span className={`text-[11px] ${pending||saved?'font-bold text-[#c5ff59]':'text-[#7893a3]'}`}>{pending?'저장 대기':saved?'✓ 예측 완료':'예측해 주세요'}</span>
    </div>
    <div className="my-3 grid grid-cols-3 gap-1.5">
      {(['HOME_WIN','DRAW','AWAY_WIN'] as const).map((result,index)=>{
        const team=index===0?home:index===2?away:null
        const key=(['home_win','draw','away_win'] as const)[index]
        const shownPoints=!pending&&saved?.result===result?saved.points:points?.[key]
        return <button type="button" key={result} aria-label={`${home.name} 대 ${away.name} ${index===0?home.name+' 승':index===2?away.name+' 승':'무승부'} 선택`} aria-pressed={value===result} disabled={disabled||fixture.closed||saved?.isSettled} onClick={()=>onPick(result)} className={`flex min-h-[144px] min-w-0 flex-col items-center justify-center gap-2 rounded-lg border px-1 py-2 text-center disabled:opacity-100 ${actualResult===result&&saved?.result===result?'border-[#5ca7ff] bg-[#17385a] text-[#a9d4ff] ring-1 ring-inset ring-[#5ca7ff]':actualResult===result?'border-[#ff646e] bg-[#54222c] text-[#ffb3ba] ring-1 ring-inset ring-[#ff646e]':value===result?'border-[#c5ff59] bg-[#2d4029] text-[#c5ff59] ring-1 ring-inset ring-[#c5ff59]':'border-[#50616b] bg-[#202c33] text-[#edf2f3] hover:border-[#9db3c1]'}`}>
          <span className="flex h-10 items-center justify-center">{team?<Badge team={team} large/>:<span className="flex h-9 w-9 items-center justify-center text-xs font-bold text-[#9db3c1]">VS</span>}</span>
          <span className="w-full break-words text-[12.1px] font-bold leading-tight">{team?.name??'무승부'}</span>
          {actualResult===result&&<span className={`text-[10px] font-bold ${saved?.result===result?'text-[#8fc5ff]':'text-[#ffb3ba]'}`}>{saved?.result===result?'예측 성공':result==='DRAW'?'실제 무승부':'실제 승리'}</span>}
          {saved?.result===result&&!pending&&<span className="text-[10px] font-bold text-[#c5ff59]">✓ 내 선택</span>}
          <span className="mt-1 text-[13px] font-bold">{percentages?`${percentages[key]}%`:'?'}</span>
          <span className="text-[11px] text-[#a7b5bd]">{shownPoints!=null?`${shownPoints}점`:'—'}</span>
        </button>
      })}
    </div>
    {saved&&<p className="mt-2 text-center text-[11px] text-[#c5ff59]">내 예측: {saved.result==='HOME_WIN'?home.name+' 승':saved.result==='AWAY_WIN'?away.name+' 승':'무승부'} · {saved.isSettled?`${saved.isCorrect?'적중':'미적중'} · 획득 ${saved.points}점`:`저장 점수 ${saved.points}점 · 미정산`}</p>}
  </article>
}

export default function App() {
  const [rankingPeriod,setRankingPeriod]=useState<'total'|'monthly'>('total')
  const [monthlyRanking,setMonthlyRanking]=useState<string[][]>([])
  const [rankingError,setRankingError]=useState('')
  const [rankingLoading,setRankingLoading]=useState(false)
  const [rankingMonth,setRankingMonth]=useState('')
  useEffect(()=>{
    if(rankingPeriod!=='monthly')return
    const controller=new AbortController();setRankingLoading(true);setRankingError('')
    read<{month:string;ranking:string[][]}>('/api/ui/monthly-ranking',undefined,controller.signal)
      .then(data=>{if(!controller.signal.aborted){setMonthlyRanking(data.ranking);setRankingMonth(data.month)}})
      .catch(error=>{if(error.name!=='AbortError')setRankingError(error.message)})
      .finally(()=>{if(!controller.signal.aborted)setRankingLoading(false)})
    return()=>controller.abort()
  },[rankingPeriod])
  useEffect(()=>{
    const main=document.querySelector('main')
    if(!main||window.parent===window)return
    const report=()=>window.parent.postMessage({type:'prediction:height',height:Math.ceil(main.getBoundingClientRect().height)+16},'*')
    const observer=new ResizeObserver(report)
    observer.observe(main);report()
    return()=>observer.disconnect()
  },[])
  const [recentFormError,setRecentFormError]=useState('')
  const [date, setDate] = useState(new Date())
  const [month, setMonth] = useState(new Date())
  const [calendarOpen, setCalendarOpen] = useState(false)
  const [selected, setSelected] = useState(0)
  const trigger = useRef<HTMLButtonElement>(null)
  const calendar = useRef<HTMLDivElement>(null)
  const [teams,setTeams]=useState<Team[]>([]),[allFixtures,setAllFixtures]=useState<Fixture[]>([]),[ranking,setRanking]=useState<string[][]>([]),[error,setError]=useState(''),[loading,setLoading]=useState(true),[prediction,setPrediction]=useState<Prediction|null>(null),[predicting,setPredicting]=useState(false)
  const [votes,setVotes]=useState<Record<string,SavedVote>>({}),[saving,setSaving]=useState<string|null>(null),[voteNotice,setVoteNotice]=useState('')
  const displayedRanking=rankingPeriod==='monthly'?monthlyRanking:ranking
  useEffect(()=>{if(voteToken)read<{votes:Record<string,SavedVote>}>('/api/ui/votes').then(d=>setVotes(d.votes)).catch(e=>setVoteNotice(e.message))},[])
  const [rewards,setRewards]=useState<Record<string,number|null>>({})
  const onReward=useCallback((id:string,result:string,points:number|null)=>setRewards(old=>old[id+':'+result]===points?old:{...old,[id+':'+result]:points}),[])
  const [saveCompleted,setSaveCompleted]=useState(false)
  const [drafts,setDrafts]=useState<Record<string,string>>({})
  const chooseVote=(fixture:Fixture,result:string)=>{if(fixture.closed)return;setSaveCompleted(false);setVoteNotice('');setDrafts(d=>{const next={...d};if(votes[fixture.id]?.result===result)delete next[fixture.id];else next[fixture.id]=result;return next})}
  const saveVotes=async()=>{if(!voteToken){setVoteNotice('로그인한 사용자만 저장할 수 있습니다.');return}setSaving('batch');setVoteNotice('');try{const d=await read<{votes:Record<string,SavedVote>}>('/api/ui/votes/batch',{votes:Object.entries(drafts).map(([match_id,result])=>({match_id,result}))});setVotes(v=>({...v,...d.votes}));setDrafts({});setSaveCompleted(true);setVoteNotice('선택한 승무패와 예상 포인트를 DB에 저장했습니다.')}catch(e){setVoteNotice((e as Error).message)}finally{setSaving(null)}}
  const convert=(rows:any[],list:Team[])=>rows.map(r=>({...r,home:list.findIndex(t=>t.modelName===r.homeName),away:list.findIndex(t=>t.modelName===r.awayName)})).filter(r=>r.home>=0&&r.away>=0)
  useEffect(()=>{const controller=new AbortController();read<any>('/api/ui/data',undefined,controller.signal).then(d=>{setTeams(d.teams);setRanking(d.ranking);setRecentFormError(d.recentFormError||'');const rows=convert(d.fixtures,d.teams);setAllFixtures(rows);if(rows.length){const first=rows.find(r=>!r.closed)??rows[rows.length-1];setDate(new Date(first.date+'T12:00:00'));}if(!d.dbAvailable)setError('DB 연결을 확인해주세요.');}).catch(e=>{if(e.name!=='AbortError')setError(e.message)}).finally(()=>setLoading(false));return()=>controller.abort()},[])
  useEffect(()=>{
    if(loading)return
    const controller=new AbortController();const key=dayKey(date)
    read<any>('/api/ui/fixtures?date='+key,undefined,controller.signal).then(data=>{if(!controller.signal.aborted)setAllFixtures(old=>[...old.filter(f=>f.date!==key),...convert(data.fixtures,teams)])}).catch(error=>{if(error.name!=='AbortError')setError(error.message)})
    return()=>controller.abort()
  },[dayKey(date),loading])
  const fixtures=allFixtures.filter(f=>f.date===dayKey(date))
  const finishedOnly=fixtures.length>0&&fixtures.every(f=>f.status==='FINISHED')
  const selectedRewards=finishedOnly?fixtures.filter(f=>votes[f.id]?.isSettled&&votes[f.id]?.isCorrect).map(f=>votes[f.id].points):fixtures.filter(f=>f.status!=='FINISHED'&&(drafts[f.id]||votes[f.id])).map(f=>drafts[f.id]?rewards[f.id+':'+drafts[f.id]]:votes[f.id].points)
  const totalReward=selectedRewards.reduce<number>((sum,value)=>sum+(value??0),0)
  const rewardLoading=selectedRewards.some(value=>value==null)
  const hasMatches=fixtures.length>0
  const match=fixtures[Math.min(selected,fixtures.length-1)]??{id:'',home:0,away:1,date:dayKey(date),time:'',win:0,draw:0,venue:'',closed:false}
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

  return <main className="min-h-[600px] w-full bg-[#0c1115] px-4 pb-7 pt-0 text-[#edf2f3] sm:px-6">
    <header className="mb-7 flex flex-wrap items-start justify-between gap-4">
      <div><h1 className="text-[44.55px] font-extrabold tracking-tight">AI 승부 예측</h1><p className="mt-2 text-[15.246px] text-[#a7b5bd]">경기 일정을 확인하고, AI 분석으로 다음 승리를 예측해 보세요.</p></div>
    </header>
    {voteNotice&&<p role="status" className="mb-4 rounded-lg bg-[#223126] p-3 text-[15.246px] text-[#c5ff59]">{voteNotice}</p>}
    {error&&<p role="alert" className="mb-4 rounded-lg bg-red-50 p-4 text-[15.246px] text-red-700">{error}</p>}
    {recentFormError&&<p role="status" className="mb-4 rounded-lg bg-[#223126] p-4 text-[15.246px] text-[#c5ff59]">{recentFormError}</p>}
    {loading&&<p role="status" className="mb-5">화면 데이터를 불러오고 있습니다.</p>}
    <div className="grid items-start gap-6 lg:grid-cols-[minmax(0,calc(66.666%_-_1rem_+_1cm))_minmax(0,1fr)]">
      <div className="flex min-w-0 flex-col gap-5">
        <section className="min-h-[165px] rounded-2xl bg-[#171f26] px-6 py-5 text-white" aria-label="주요 경기">
          {hasMatches ? <><div className="flex flex-wrap items-center gap-x-12 gap-y-2 border-b border-white/15 pb-0 text-[13.068px] text-[#a7b5bd]"><span className="text-[26.136px] font-semibold tracking-wide">PREMIER LEAGUE</span><span>프리미어리그 · {match.date} {match.time} · {match.venue || "경기 전"}</span></div>
            <div className="mt-6 flex items-center justify-between gap-2"><div className="flex items-center gap-3"><Badge team={home} large /><div><h2 className="text-[21.78px] font-bold sm:text-[26.136px]"><TeamName team={home}/></h2><p className="mt-1 text-[13.068px] text-[#a7b5bd]">홈</p></div></div><div className="text-center"><p className="text-[21.78px] font-bold text-[#a7b5bd]">VS</p><span className="mt-3 block rounded-full bg-[#2a3630] px-5 py-1 text-[13.068px]">경기 전</span></div><div className="flex items-center gap-3"><Badge team={away} large /><div><h2 className="text-[21.78px] font-bold sm:text-[26.136px]"><TeamName team={away}/></h2><p className="mt-1 text-[13.068px] text-[#a7b5bd]">원정</p></div></div></div></>
            : <><p className="text-[13.068px] font-semibold text-[#a7b5bd]">MATCH DAY</p><h2 className="mt-4 text-[25.047px] font-bold">날짜를 바꿔 다음 경기를 찾아보세요</h2><p className="mt-5 text-[15.246px] text-[#a7b5bd]">경기가 있는 날에는 AI 승부 예측과 분석을 확인할 수 있어요.</p></>}
        </section>
        <section className="rounded-2xl bg-[#171f26] p-4 sm:p-6" aria-label="경기 일정">
          <div className="flex flex-wrap items-center justify-between gap-3"><div className="flex flex-wrap items-center gap-3"><h2 className="text-xl font-bold">경기 일정</h2><button type="button" onClick={()=>void saveVotes()} disabled={saving!==null||Object.keys(drafts).length===0} className="rounded-lg bg-[#c5ff59] px-4 py-2 text-sm font-bold text-[#11180c] disabled:opacity-40">{saving!==null?"저장 중…":saveCompleted?"저장완료":`저장${Object.keys(drafts).length ? ` (${Object.keys(drafts).length})` : ""}`}</button><span className="text-sm font-bold text-[#c5ff59]">{finishedOnly?"획득 포인트":"총합"} {rewardLoading?"계산 중...":`${totalReward}점`}</span>{hasMatches && <span className="text-sm text-[#a7b5bd]">총 {fixtures.length}경기</span>}</div>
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
          {hasMatches ? <div className="mt-5 grid grid-cols-1 items-start gap-2 sm:grid-cols-2 xl:grid-cols-4">{fixtures.map((fixture,i)=><FixtureVoteCard key={fixture.id} fixture={fixture} home={teams[fixture.home]} away={teams[fixture.away]} value={drafts[fixture.id]??votes[fixture.id]?.result} pending={Boolean(drafts[fixture.id])} saved={votes[fixture.id]} disabled={saving!==null} selected={selected===i} onReward={onReward} onPick={result=>{setSelected(i);chooseVote(fixture,result)}} onOpen={()=>setSelected(i)}/>)}</div>
            : <><p className="mt-6 text-sm text-[#a7b5bd]">조회 결과 0경기</p><div className="flex min-h-[218px] flex-col items-center justify-center text-center"><h3 className="mt-8 text-[26.62px] font-bold">예정된 경기가 없습니다</h3><p className="mt-4 text-sm text-[#a7b5bd]">다른 날짜를 선택해 경기 일정을 확인해 주세요.</p><button onClick={openCalendar} className="mt-7 min-h-11 rounded-lg bg-[#c5ff59] px-9 text-sm font-semibold text-[#11180c] hover:bg-[#d4ff86]">다른 날짜 선택</button></div></>}
        </section>
        {match.status!=='FINISHED'&&<section className="min-h-[258px] rounded-2xl bg-[#171f26] p-6" aria-live="polite">
          {hasMatches ? <><div className="flex items-center justify-between"><h2 className="text-[21.78px] font-bold">{match.closed?'지난 경기 참고 예측':'경기 전 승리 예측'}</h2></div>
            {match.closed&&<p className="mt-2 text-xs text-[#a7b5bd]">현재 모델의 참고용 재계산입니다. 경기 당시 확률과 다를 수 있으며 저장된 지급 점수는 변경되지 않습니다.</p>}
            {!prediction&&<p className="mt-5 text-[15.246px] text-[#a7b5bd]">{predicting ? "경기 예측을 계산하고 있습니다…" : "예측 결과를 불러오지 못했습니다."}</p>}
            {prediction&&<><div className="mt-6 flex h-3.5 gap-0.5 overflow-hidden rounded-md" aria-label={`${home.name} ${win}%, 무승부 ${draw}%, ${away.name} ${lose}%`}><div style={{ width: `${win}%` }} className="rounded-r-md bg-[#c5ff59]" /><div style={{ width: `${draw}%` }} className="bg-[#75877c]" /><div style={{ width: `${lose}%` }} className="rounded-l-md bg-[#405d53]" /></div>
            <div className="mt-2 flex justify-between gap-2 text-[13.068px]"><span className="font-bold text-[#c5ff59]">{home.name} {win}%</span><span className="text-[#a7b5bd]">무승부 {draw}%</span><span className="font-bold text-[#c5ff59]">{away.name} {lose}%</span></div>
            <div className="mt-4 grid grid-cols-3 gap-2 text-center text-[13.068px]">{(['home_win','draw','away_win'] as const).map((k,i)=>{
              const result=(['HOME_WIN','DRAW','AWAY_WIN'] as const)[i]
              const active=(drafts[match.id]??votes[match.id]?.result)===result
              const points=!drafts[match.id]&&votes[match.id]?.result===result?votes[match.id].points:prediction.points[k]
              return <button type="button" key={k} aria-pressed={active} disabled={saving!==null||Boolean(match.closed)||votes[match.id]?.isSettled} onClick={()=>chooseVote(match,result)} className={`rounded-lg border px-2 py-3 disabled:opacity-50 ${active?'border-[#c5ff59] bg-[#2d4029] text-[#c5ff59] ring-1 ring-inset ring-[#c5ff59]':'border-transparent bg-[#222d35] hover:border-[#70828c]'}`}><span>{['홈승','무승부','원정승'][i]} 예상 포인트</span><b className="mt-1 block text-[19.602px]">{points===null?'계산 불가':`${points}점`}</b></button>
            })}</div></>}
            <div className="mt-5 grid grid-cols-[1fr_90px_1fr] gap-y-3 border-t border-[#303c43] pt-4 text-center text-[15.246px]">
              <div><div className="flex items-center justify-center gap-2"><Badge team={home}/><h3 className="text-[25.483px] font-bold"><TeamName team={home}/></h3></div><SeasonRecord team={home}/></div><span className="self-center font-bold text-[#a7b5bd]">VS</span><div><div className="flex items-center justify-center gap-2"><Badge team={away}/><h3 className="text-[25.483px] font-bold"><TeamName team={away}/></h3></div><SeasonRecord team={away}/></div>
              <FormBadges team={home}/><span title="EPL 종료 경기 최대 5개 · 왼쪽이 오래된 경기, 오른쪽이 최신 경기 · 평균 득실점도 같은 경기 기준" className="mt-2 text-[13.068px] text-[#a7b5bd]">최근 EPL 5경기</span><FormBadges team={away}/>
              <span>{home.goals}</span><span className="text-[13.068px] text-[#a7b5bd]">평균 득점</span><span>{away.goals}</span>
              <span>{home.conceded}</span><span className="text-[13.068px] text-[#a7b5bd]">평균 실점</span><span>{away.conceded}</span>
            </div></> : <><h2 className="text-[21.78px] font-bold">AI 분석 안내</h2><h3 className="mt-7 text-[17.424px] font-semibold">경기가 예정된 날짜를 선택하면</h3><p className="mt-2 text-[15.246px] text-[#a7b5bd]">승무패 확률과 팀별 최근 경기 기록이 여기에 표시됩니다.</p></>}
        </section>}
      </div>
      <aside className="flex flex-col gap-5">
        <section className="rounded-2xl bg-[#171f26] px-6 py-5"><h2 className="text-[23.958px] font-bold">포인트 랭킹</h2><div className="mt-4 grid grid-cols-2 gap-2">{(['total','monthly'] as const).map(period=><button type="button" key={period} onClick={()=>setRankingPeriod(period)} aria-pressed={rankingPeriod===period} className={`rounded-lg px-2 py-2 text-xs font-bold ${rankingPeriod===period?'bg-[#c5ff59] text-black':'bg-[#222d35] text-[#a7b5bd]'}`}>{period==='total'?'누적 총합 순위':'월간 종합 순위'}</button>)}</div>{rankingPeriod==='monthly'&&<p className="mt-2 text-[29.04px] text-[#a7b5bd]">{rankingMonth}</p>}{rankingLoading&&<p role="status">Loading...</p>}{rankingError&&<p role="alert">{rankingError}</p>}
          <div className="mt-5 grid grid-cols-[40px_1fr_72px] px-1 pb-3 text-[13.068px] text-[#a7b5bd]"><span>등수</span><span>닉네임</span><span className="text-right">포인트</span></div>
          {!rankingLoading&&!rankingError&&displayedRanking.length===0&&<p className="py-8 text-center text-[15.246px] text-[#a7b5bd]">아직 지급된 포인트 기록이 없습니다.</p>}<ol>{displayedRanking.map(([name, points], i) => <li key={name} className={`grid min-h-12 grid-cols-[40px_1fr_78px] items-center px-2 text-[15.246px] ${i === 0 ? '-mx-2 rounded-lg bg-[#273529]' : 'border-b border-[#29353c] last:border-0'}`}><span className={`font-bold ${i === 0 ? 'text-[#c5ff59]' : i < 3 ? 'text-[#c5ff59]' : 'text-[#a7b5bd]'}`}>{i + 1}</span><span className={i < 3 ? 'font-bold' : ''}>{name}{i===0&&<span className="ml-1" aria-label="1st">👑</span>}</span><span className="text-right text-[13.068px] font-bold">{points} P</span></li>)}</ol>
          <p className="mt-6 rounded-lg bg-[#222d35] px-3 py-3 text-center text-[13.068px] text-[#a7b5bd]">{rankingPeriod==='monthly'?'이번 달 실제 지급된 포인트 기준입니다':'실제 지급된 누적 포인트 기준입니다'}</p>
        </section>
        <section className="rounded-2xl bg-[#223126] p-6"><h2 className="text-[15.246px] font-bold text-[#c5ff59]">예측은 가볍게, 분석은 꼼꼼하게</h2><p className="mt-3 text-[13.068px] leading-6 text-[#a7b5bd]">달력에서 날짜를 선택해 경기 일정을 확인하세요.<br />AI 승률은 경기 전 기록을 기반으로 한 참고 정보입니다.</p></section>
      </aside>
    </div>
  </main>
}
