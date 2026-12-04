-- GitHub 예약 실행(schedule)은 서버 사정에 따라 자주 건너뛰어져서,
-- Supabase가 매시간 GitHub 워크플로를 직접 실행시키도록 하는 설정입니다.
-- Supabase 대시보드 → SQL Editor 에 붙여넣고, 아래 '여기에_깃허브_토큰' 만 바꾼 뒤 Run.

-- 1) 필요한 기능 켜기
create extension if not exists pg_cron;
create extension if not exists pg_net;

-- 2) GitHub 토큰을 암호화 보관함(Vault)에 저장 (한 번만 실행)
select vault.create_secret('여기에_깃허브_토큰', 'gh_dispatch_token');

-- 3) 매일 09:23 ~ 21:23 (한국시간), 1시간마다 실행  ※ cron 시간은 UTC 기준
select cron.schedule(
  'insta-sync-hourly',
  '23 0-12 * * *',
  $$
  select net.http_post(
    url     := 'https://api.github.com/repos/yoojeongheon/kwsggcmp-insta-sync/actions/workflows/insta-sync.yml/dispatches',
    headers := jsonb_build_object(
      'Authorization', 'Bearer ' || (select decrypted_secret from vault.decrypted_secrets where name = 'gh_dispatch_token'),
      'Accept', 'application/vnd.github+json',
      'X-GitHub-Api-Version', '2022-11-28',
      'User-Agent', 'supabase-cron',
      'Content-Type', 'application/json'
    ),
    body    := '{"ref":"main","inputs":{"dry_run":"false","backfill":"0"}}'::jsonb
  );
  $$
);

-- ── 확인용 ──────────────────────────────────────────
-- 등록된 예약 보기:      select * from cron.job;
-- 최근 실행 결과 보기:    select status, return_message, start_time from cron.job_run_details order by start_time desc limit 5;
-- GitHub 응답 보기:      select status_code, content, created from net._http_response order by created desc limit 5;   (204 = 성공)
-- 예약 끄기:            select cron.unschedule('insta-sync-hourly');
-- 토큰 교체:            select vault.update_secret((select id from vault.secrets where name='gh_dispatch_token'), '새_토큰');
