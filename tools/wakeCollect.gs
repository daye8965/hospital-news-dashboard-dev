/**
 * 뉴스 수집 깨우기 — 구글 Apps Script
 *
 * GitHub 예약 실행(cron)이 많이 밀려서 아침에 도착하지 않는 날이 생겼다.
 * (2026-12-01은 오후 2시 50분, 12-02는 밤 10시 7분에야 돌았다)
 * 구글 서버는 24시간 깨어 있고 시간 트리거가 정확하므로, 정해진 시각에
 * GitHub에 "지금 돌려라"를 한 번 찔러 주는 알람시계로만 쓴다.
 *
 * 뉴스 데이터는 건드리지 않는다. 하는 일은 HTTP 요청 두세 번이 전부다.
 */

const REPOS = [
  'daye8965/hospital-news-dashboard',
  'daye8965/hospital-news-dashboard-dev',
];
const WORKFLOW = 'naver_news.yml';

/** 트리거가 부르는 함수 */
function wakeCollect() {
  const token = PropertiesService.getScriptProperties().getProperty('GH_TOKEN');
  if (!token) { notify('GH_TOKEN이 스크립트 속성에 없습니다.'); return; }

  const today = Utilities.formatDate(new Date(), 'Asia/Seoul', 'yyyy-MM-dd');
  const lines = [];

  REPOS.forEach(function (repo) {
    // 오늘 이미 돌았는지 본다. **확인 자체가 실패하면 그냥 깨운다** —
    // 건너뛰면 그날 아침을 통째로 놓친다. 중복 실행은 해롭지 않지만 안 도는 건 해롭다
    let done = false;
    try {
      done = ranToday(repo, token, today);
    } catch (e) {
      lines.push(repo + ' : 확인이 안 돼서(' + e + ') 그냥 깨웁니다');
    }
    if (done) { lines.push(repo + ' : 오늘 이미 돌아서 건너뜀'); return; }

    try {
      const code = dispatch(repo, token);
      lines.push(repo + (code === 204 ? ' : 깨웠습니다' : ' : 실패 ' + code));
    } catch (e) {
      lines.push(repo + ' : 오류 ' + e);
    }
  });

  const body = lines.join('\n');
  console.log(body);
  if (/실패|오류/.test(body)) notify(body);   // 조용히 죽지 않게
}

/** 워크플로를 깨운다. 일시적인 연결 실패가 있어 5초 쉬고 한 번 더 시도한다 */
function dispatch(repo, token) {
  for (var i = 0; i < 2; i++) {
    try {
      return UrlFetchApp.fetch(
        'https://api.github.com/repos/' + repo + '/actions/workflows/' + WORKFLOW + '/dispatches',
        {
          method: 'post',
          contentType: 'application/json',
          headers: { Authorization: 'Bearer ' + token, Accept: 'application/vnd.github+json' },
          payload: JSON.stringify({ ref: 'main' }),
          muteHttpExceptions: true,
        }).getResponseCode();
    } catch (e) {
      if (i) throw e;
      Utilities.sleep(5000);
    }
  }
}

/** 오늘(KST) 이미 실행된 적이 있나 */
function ranToday(repo, token, today) {
  const res = UrlFetchApp.fetch(
    'https://api.github.com/repos/' + repo + '/actions/workflows/' + WORKFLOW + '/runs?per_page=10',
    {
      headers: { Authorization: 'Bearer ' + token, Accept: 'application/vnd.github+json' },
      muteHttpExceptions: true,
    });
  if (res.getResponseCode() !== 200) return false;   // 모르겠으면 그냥 깨운다
  return JSON.parse(res.getContentText()).workflow_runs.some(function (r) {
    return Utilities.formatDate(new Date(r.created_at), 'Asia/Seoul', 'yyyy-MM-dd') === today;
  });
}

function notify(body) {
  MailApp.sendEmail(Session.getEffectiveUser().getEmail(), '[뉴스 수집] 깨우기 문제', body);
}

/** 토큰과 읽기 권한만 확인한다. 깨우지는 않는다 */
function testToken() {
  const token = PropertiesService.getScriptProperties().getProperty('GH_TOKEN');
  if (!token) { console.log('GH_TOKEN이 없습니다. 프로젝트 설정 → 스크립트 속성에 넣으세요.'); return; }
  REPOS.forEach(function (repo) {
    const res = UrlFetchApp.fetch(
      'https://api.github.com/repos/' + repo + '/actions/workflows/' + WORKFLOW + '/runs?per_page=1',
      {
        headers: { Authorization: 'Bearer ' + token, Accept: 'application/vnd.github+json' },
        muteHttpExceptions: true,
      });
    const code = res.getResponseCode();
    if (code === 200) {
      const last = JSON.parse(res.getContentText()).workflow_runs[0];
      console.log(repo + ' : OK — 마지막 실행 ' +
        Utilities.formatDate(new Date(last.created_at), 'Asia/Seoul', 'yyyy-MM-dd HH:mm'));
    } else {
      console.log(repo + ' : 실패 ' + code + ' ' + res.getContentText().slice(0, 200));
    }
  });
}

/**
 * 쓰기 권한만 미리 확인한다. 실제로 깨우지는 않는다.
 * 없는 브랜치 이름을 보내 응답 코드만 본다 — 422면 권한 OK, 403이면 권한 부족
 */
function testDispatchPermission() {
  const token = PropertiesService.getScriptProperties().getProperty('GH_TOKEN');
  REPOS.forEach(function (repo) {
    const res = UrlFetchApp.fetch(
      'https://api.github.com/repos/' + repo + '/actions/workflows/' + WORKFLOW + '/dispatches',
      {
        method: 'post',
        contentType: 'application/json',
        headers: { Authorization: 'Bearer ' + token, Accept: 'application/vnd.github+json' },
        payload: JSON.stringify({ ref: '권한확인용-없는-브랜치' }),
        muteHttpExceptions: true,
      });
    const code = res.getResponseCode();
    console.log(repo + ' : ' + code + (
      code === 422 ? '  → 쓰기 권한 OK (브랜치만 없음. 정상입니다)' :
      code === 403 ? '  → 권한 부족. 토큰의 Actions를 Read and write로 바꾸세요' :
      code === 404 ? '  → 저장소를 못 찾음. 토큰에 이 저장소가 포함됐는지 보세요' :
      '  → ' + res.getContentText().slice(0, 150)));
  });
}
