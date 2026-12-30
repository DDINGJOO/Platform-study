# Platform-study

플랫폼을 운영하다 마주친 문제를 실험으로 다시 살펴봅니다. 장애가 났을 때 무엇을 의심했는지, 어떤 로그와 지표를 보고 생각을 바꿨는지, 같은 현상을 어떻게 재현할 수 있는지 기록합니다.

[블로그에서 읽기](https://dding-shark.tistory.com/) · [글 원본](posts/) · [실습 코드와 실행 기록](labs/)

## 재시도를 두 번씩 하면 마지막 서비스는 몇 번 호출될까?

서비스 세 개를 차례로 연결하고 마지막 서비스가 항상 HTTP 503을 반환하게 했습니다. 각 단계에서 두 번까지 재시도하면 첫 시도를 포함해 최대 세 번씩 요청을 보냅니다. 계산대로라면 사용자 요청 한 건에 마지막 서비스가 최대 27번 호출됩니다.

요청을 한 건씩 보냈을 때는 예상대로 **27번**이었습니다. 초당 100건을 보내자 요청당 평균 **3.3번**으로 줄었습니다. Envoy가 동시에 처리할 수 있는 재시도 수를 3개로 제한하고 있었습니다. 같은 부하에서 상한을 10,000개로 높이자 다시 27번이 됐습니다.

[실험 과정 읽기](https://dding-shark.tistory.com/607) · [Envoy 설정과 측정 결과 보기](labs/traffic/tm-05-retry/)

## 주제별로 읽기

| 주제 | 글 | 관련 자료 |
| --- | --- | --- |
| 장애 대응 | [서비스가 멈추기 직전, 평소에 찍히던 오류까지 사라진 이유는 뭘까?](https://dding-shark.tistory.com/497) | [장애 회고](posts/work/ops/incident-oom/) |
| 관측성 | [주문과 결제 사이에 Kafka가 있어도 트레이스가 이어질까?](https://dding-shark.tistory.com/600) | [샘플 앱과 트레이스 조회](labs/observability/tracing-02-kafka/) |
| Kubernetes | [kubelet과 containerd를 재시작해도 컨테이너는 왜 계속 돌까?](https://dding-shark.tistory.com/750) | [재시작 전후의 실행 기록](labs/devops/k8s-study/out/26-restart-runtime.txt) |
| MySQL | [교착과 잠금 대기 시간 초과는 각각 어디까지 롤백할까?](https://dding-shark.tistory.com/678) | [SQL과 Spring 실험](labs/db/dl-05-rollback-scope/) |
| 오픈소스 기여 | [Spinnaker에서 취소한 파이프라인이 다시 시작되는 문제를 어떻게 고쳤을까?](https://dding-shark.tistory.com/697) | [재현 환경과 테스트](labs/open-source-contribute/spinnaker/repro.md) |
| JJAM-TONG 개발기 | [메서드 10만 개의 호출 관계를 조회할 때 PostgreSQL과 Neo4j 중 어느 쪽이 빠를까?](https://dding-shark.tistory.com/740) | [설계와 구현 기록](posts/project/jjam-tong/) |

## 저장소 구성

- [`posts/`](posts/)에는 블로그에 올리는 글의 HTML 원본을 둡니다. 한 편을 한 파일로 관리하고, 같은 시리즈의 글과 이미지를 한 디렉터리에 모읍니다.
- [`labs/`](labs/)에는 실험에 사용한 코드와 설정, 실행 결과를 둡니다. 실습을 따라 할 때는 해당 디렉터리의 README에서 환경과 버전을 먼저 확인하세요.

디렉터리 이름은 `tracing-02-kafka`처럼 영문 소문자와 숫자를 쓰고 단어 사이를 하이픈으로 잇습니다. 티스토리 카테고리 이름은 [시리즈 설정](tistory-series.json)에서 관리합니다.
