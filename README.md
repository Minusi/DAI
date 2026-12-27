# DAI

로컬 Codex와 Git에 프로젝트별 커밋 규칙을 설치한다. 게임 엔진이나 빌드 도구에는 의존하지 않는다.
`kit/`에 배포 원본이 있고 설치본은 DAI 저장소가 없어도 동작한다.

## 설치와 업데이트

Git과 Python 3.11 이상이 필요하다. Git과 Codex 모두 `python`으로 같은 환경을 실행할 수 있어야 한다.
DAI 루트에서 대상 Git 저장소의 최상위 경로를 지정한다.

```powershell
python -I install.py "C:\work\my-project" --dry-run
python -I install.py "C:\work\my-project"
```

1. 대상 프로젝트에서 `git status`와 변경 내용을 확인한다. 설치기는 커밋하거나 push하지 않는다.
2. Codex CLI의 `/hooks`에서 `UserPromptSubmit`과 `Stop`의 소스와 명령을 검토하고 신뢰한다.
3. 새 로컬 세션에서 설명 요청을 한 번 보낸 뒤 대상 프로젝트에서 `python -I .harness/doctor.py`를 실행한다.
   두 이벤트의 최근 시각이 나오면 호출 기록이 있는 것이다. 현재 세션 기록은 요청 처리 중에만 존재한다.
   신뢰 항목의 존재와 현재 명령의 실제 신뢰 상태는 다를 수 있으므로 후자는 `/hooks`에서 확인한다.
4. 실행 코드와 정책, 훅을 프로젝트에 함께 커밋한다. 새로 복제한 환경은 설치기를 다시 실행하거나
   기존 Git 훅이 없는 경우 `git config --local core.hooksPath .githooks`를 설정하고 Codex 훅을 신뢰한다.

새 버전도 동일한 명령으로 설치한다. 관리 파일이 마지막 설치 이후 바뀌면 덮어쓰기 전에 중단한다.
설정과 정책은 처음에만 복사한다. 삭제되거나 이름이 바뀐 과거 버전의 파일은 자동으로 지우지 않는다.

## 프로젝트 설정

- `.harness/config.toml`에서 자동 커밋과 amend, 제목 형식, 파트, 예시, 진단 기록을 설정한다.
  `{part}`, `{category}`, `{summary}`를 각각 한 번씩 쓰고 요약으로 끝낸다.
  예를 들어 `[{part}][{category}] {summary}` 또는 `{part}({category}) {summary}`를 쓸 수 있다.
  `language`는 AI 작성 지침이다. Git은 형식과 선택적으로 파트 목록을 검사한다.
- `.harness/policies/commit.md`에서 팀의 판단 기준을 바꾼다. 사용자 요청 시 Codex에 전달된다.
- `commit.enabled = false`는 DAI의 자동 커밋과 제목 검증을 모두 끈다.
  `commit.auto_commit = false`는 자동 커밋만 끈다.
- `.harness-local/`은 Git에서 제외한다. 세션별로 시작 HEAD와 기존 변경 경로를 기록한다.
  진단 로그에는 각 이벤트의 마지막 시각만 남긴다.

## 동작 및 제한

- Codex가 변경 내용을 검토하고 `python -I .harness/run.py new -m "[문서][설치] 설치 절차 수정" -- README.md`처럼
  파일을 지정한다. 피드백으로 직전 작업을 보완할 때는 `amend`를 쓴다.
  작업 시작 전 변경된 파일은 통째로 제외한다. 작업 중 같은 파일에 사용자 수정이 섞이면 AI가 직접 확인해 제외해야 한다.
- 해당 작업 도중 HEAD가 바뀌거나 병합 등이 진행 중이면 커밋을 중단한다.
  자동 amend는 이 작업 트리의 마지막 하네스 커밋에 한정한다. 로컬 원격 추적 브랜치나 태그에 포함된 커밋은 거부한다.
  서버에만 있는 push는 감지할 수 없다. 수동 Git 명령에는 AI용 보호 조건이 적용되지 않는다.
- 제목 검증은 일반 커밋뿐 아니라 Git이 훅을 호출하는 병합과 되돌리기에도 적용한다.
  종료 시 새 미커밋 파일이 있으면 한 번 재확인을 요청한다.
- 기본 Git 훅 폴더가 비었으면 `.githooks`를 연결한다. 다른 훅이 있으면 활성 폴더에 두 실행 파일만 추가한다.
  `.git/hooks`에 설치된 파일과 Git 설정은 복제되지 않는다. 기존 동명 훅, 외부 공유 폴더,
  Husky 관리 폴더가 충돌하면 자동 설치를 멈추므로 해당 훅 관리자에서 두 실행 파일을 직접 연동한다.

## 개발

공통 처리 코드는 `kit/.harness/core/`, Codex 연동은 `kit/.harness/adapters/`에 있다.
`python -I tests/test_commit.py`로 임시 저장소에서 설치, 검증, 사용자 변경 보호와 세션 격리를 테스트한다.
실제 Codex 세션에서 훅을 호출하는 검증은 별도로 한다.
