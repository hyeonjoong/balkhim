# balkhim (밝힘)

AI를 어떻게 썼는지 밝히는 문장을, 기억이 아니라 기록으로 만들어 주는 도구입니다.

학술지, 연구비 기관, 회사가 AI 사용 내용을 적어 달라고 합니다. 몇 주 뒤에 기억만으로 쓰면 빠지는 내용이 생기기 쉽습니다. 밝힘은 프로젝트 폴더 하나의 Claude Code 세션 기록과 git 이력을 읽어 다음을 정리합니다.

- 어떤 모델을 언제, 몇 개 세션에서 썼는지
- 무슨 일에 썼는지(글쓰기, 수정, 코드, 분석, 문헌 검색, 그림, 번역). 판단 규칙과 근거를 함께 보여 줍니다.
- 지금 파일에 있는 줄이 어디서 왔는지

그다음 영어와 한국어 문안을 네 가지 형식(일반, ICMJE, 짧은 형식, 풀 리퀘스트)으로 씁니다. 본인만 알 수 있는 것은 대괄호로 비워 둡니다. 사람이 확인했다는 말은 대신 쓰지 않습니다. 모든 문안에 실제 사용이 기록보다 많을 수 있다고 적습니다.

```text
                                 AI   AI, changed  own, AI edit           own       unclear   lines
  + introduction.md         4 (67%)             -             -             -       2 (33%)       6
    methods.md                    -             -       1 (25%)       3 (75%)             -       4
```

위 예시는 지어낸 폴더입니다. 전체 출력은 [examples/sample-output.txt](https://github.com/hyeonjoong/balkhim/blob/main/examples/sample-output.txt)에 있습니다.

## 시작하기

```bash
pip install git+https://github.com/hyeonjoong/balkhim
```

프로젝트 폴더에서 실행합니다.

```bash
balkhim
```

Python 3.11 이상이 필요합니다. 읽기만 하며(`--out`을 쓰면 새 파일 하나를 만듭니다), 아무것도 외부로 보내지 않습니다. 검색어와 명령은 출력에 나오지 않습니다. 입력한 메시지는 `--prompts`를 붙일 때만 나옵니다.

자주 쓰는 옵션: `--since 2026-11-01`(그날 이후만), `--exclude "*.lock"`(파일 제외), `--everywhere`(다른 폴더에서 시작한 세션도 찾기), `--form icmje --lang ko`(형식과 언어 고르기), `--json`, `--out 파일`(이미 있는 파일은 덮어쓰지 않음).

## 줄의 출처

| 표시 | 뜻 |
|---|---|
| AI | AI가 쓴 그대로 |
| AI, changed | AI가 쓴 뒤 기록 밖에서 바뀜 |
| own, AI edit | 원래 있던 줄을 AI가 고침 |
| own | AI가 썼다는 기록이 없음 |
| unclear | 기록으로는 알 수 없음 |

스크립트가 돌았던 사이에 바뀐 줄은 본인이 고쳤더라도 unclear로 둡니다. 기록이 둘을 구분하지 못하기 때문입니다. 파일의 첫 기록보다 먼저 스크립트가 돌았을 때도 같습니다. 다만 git으로 더 오래된 줄임을 알 수 있으면 own으로 둡니다. 백그라운드 명령은 끝났다는 기록이 나올 때까지, 그런 기록이 없으면 지금까지 실행 중인 것으로 봅니다.

## 한계

- Claude Code는 세션 기록을 기본 30일 뒤에 지웁니다(Claude Desktop의 세션은 기본으로 남습니다). 지워진 기간은 알 수 없으니 작업 직후에 실행하고 결과를 보관하세요.
- Claude Code만 읽습니다. 브라우저 채팅, 다른 AI, 다른 컴퓨터나 클라우드의 세션은 직접 적어야 합니다.
- 백그라운드 명령은 세션 기록이나 명령 안의 `&`, `nohup`, `setsid`, `disown`으로 알아봅니다. 다른 방법으로 분리되어 실행된 프로그램이 나중에 쓴 줄은 own으로 나올 수 있습니다.
- 개발 서버처럼 끝난 기록이 없는 백그라운드 명령이 있으면, 그 뒤에 직접 쓴 줄도 unclear가 됩니다.
- 줄 수는 대략의 척도입니다. 누구의 생각이었는지는 말해 주지 않습니다.
- Word, PDF, 노트북 파일은 줄 출처를 계산하지 않습니다.
- ICMJE와 리눅스 커널 지침만 원문을 열어 확인했습니다(2026-12-30). 내 학술지와 기관의 규정은 따로 확인해야 합니다.

자세한 설명은 [영어 README](https://github.com/hyeonjoong/balkhim/blob/main/README.md), 설계 이유는 [기획서](https://github.com/hyeonjoong/balkhim/blob/main/docs/planning.ko.md)에 있습니다. MIT 라이선스.
