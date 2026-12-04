"""Latest completed EPL form for display, independent of model training history."""
from datetime import datetime, timedelta, timezone
from src.backend.services import goal_predict_service as goal
import requests
import psycopg


def fixture_detail(api_key, match_id):
    from urllib.parse import quote
    path='/fixtures/'+quote(str(match_id),safe='')
    def load():
        response=requests.get('https://api.goal-api.com/v1'+path,headers={'Authorization':'Bearer '+api_key},timeout=20)
        response.raise_for_status()
        data=response.json().get('data')
        if not isinstance(data,dict) or str(data.get('id'))!=str(match_id):
            raise ValueError('Unexpected fixture detail')
        return data
    return goal._page_cache.get(api_key+':detail:'+str(match_id),lambda data:86400 if data.get('matchStatus')=='FINISHED' else 600,load)


def candidate_fixtures(now):
    from src.backend.database.db import _get_database_url
    with psycopg.connect(_get_database_url(),connect_timeout=10) as conn:
        return conn.execute('''SELECT m.match_id,m.match_datetime,h.team_name_en,a.team_name_en
            FROM matches m JOIN teams h ON h.team_id=m.home_team_id JOIN teams a ON a.team_id=m.away_team_id
            WHERE m.league_id=%s AND m.match_datetime BETWEEN %s AND %s
              AND m.status NOT IN ('CANCELLED','POSTPONED')
            ORDER BY m.match_datetime DESC,m.match_id''',(goal.EPL_ID,now-timedelta(days=120),now)).fetchall()


def recent_form(api_key, team_names, now=None, candidates=None):
    now = now or datetime.now(timezone.utc)
    cutoff = now - timedelta(days=120)
    games = {name: {} for name in team_names}
    # DB supplies IDs only; status, goals and results always come from fixture detail.
    candidates=candidate_fixtures(now) if candidates is None else candidates
    seen=set()
    for match_id,kickoff,db_home,db_away in sorted(candidates,key=lambda row:row[1],reverse=True):
        wanted={goal.canonical_team(db_home),goal.canonical_team(db_away)} & set(games)
        if match_id in seen or not any(len(games[name])<5 for name in wanted):
            continue
        seen.add(match_id)
        match=fixture_detail(api_key,match_id)
        if match.get('leagueId') != goal.EPL_ID or match.get('matchStatus') != 'FINISHED':
            continue
        try:
            stamp = str(match['matchDate'])
            if len(stamp) == 10:
                stamp += 'T' + (match.get('matchTime') or '00:00')
            day = datetime.fromisoformat(stamp.replace('Z', '+00:00'))
            if day.tzinfo is None:
                day = day.replace(tzinfo=timezone.utc)
            if not cutoff <= day <= now:
                continue
            home = goal.canonical_team(match['homeTeamName'])
            away = goal.canonical_team(match['awayTeamName'])
            raw = (match.get('homeTeamFtScore'), match.get('awayTeamFtScore'))
            if any(v is None or isinstance(v, bool) for v in raw):
                continue
            hg, ag = (int(str(v)) for v in raw)
            if min(hg, ag) < 0:
                continue
        except (KeyError, TypeError, ValueError):
            continue
        identity = (day, home, away)
        for team, gf, ga in ((home, hg, ag), (away, ag, hg)):
            if team in games:
                games[team][identity] = (day, gf, ga)
        if all(len(rows) >= 5 for rows in games.values()):
            break

    stats = {}
    for name, matches in games.items():
        rows = sorted(matches.values(), key=lambda row: row[0])[-5:]
        stats[name] = {
            'form': ' '.join('승' if gf > ga else '무' if gf == ga else '패' for _, gf, ga in rows) or '—',
            'goals': f'{sum(gf for _, gf, _ in rows)/len(rows):.2f}' if rows else '—',
            'conceded': f'{sum(ga for _, _, ga in rows)/len(rows):.2f}' if rows else '—',
            'recentMatchCount': len(rows),
            'recentMatches': [{'date': day.isoformat(), 'goals': gf, 'conceded': ga} for day, gf, ga in rows],
        }
    return stats
