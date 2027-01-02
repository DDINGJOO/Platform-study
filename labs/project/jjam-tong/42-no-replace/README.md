# 42편 실험: 준비한 파일에 최종 이름을 붙이는 방법 비교

Python 3.9 이상만 있으면 된다. 인자로 시험할 폴더를 넘기면 그 폴더의 파일시스템에서 돌린다.

```sh
python3 claim.py /tmp                                  # macOS APFS
docker volume create claim-lab
docker run --rm -v "$PWD/claim.py:/claim.py:ro" -v claim-lab:/vol --tmpfs /ram \
  python:3.12-slim sh -c 'mkdir -p /overlay && python /claim.py /overlay /vol /ram'
docker volume rm claim-lab
```

방법마다 세 가지를 본다.

1. 최종 이름에 이미 파일이 있을 때 그 내용이 남는가
2. 두 프로세스가 같은 이름을 동시에 붙일 때 몇이나 성공하는가(200번). 이름을 붙이는 호출 바로 앞에서 둘이 만나게 해 일부러 겹쳤다
3. 절반을 쓴 순간 강제로 죽으면 무엇이 남고, 다시 설치할 수 있는가

- 결과: [out/apfs.txt](out/apfs.txt) (macOS, APFS), [out/linux.txt](out/linux.txt) (Docker의 Linux 6.12, OverlayFS·ext4·tmpfs)
- NTFS는 돌리지 않았다.
- 「쓸 수 없음」은 첫 시험의 오류 코드로만 판단한다. 첫 시험은 최종 이름에 파일을 미리 두고 하므로 `link`와 `renameat2`는 지원하지 않는 파일시스템에서도 `EEXIST`가 먼저 나와 이 표시가 안 나올 수 있다. 「하나만 성공 200번」과 「다시 설치하면 성공」까지 함께 본다.
- 짬통의 설치 절차를 대신하는 코드가 아니다. 디렉터리 확인, 권한, 바이트 재확인은 들어 있지 않다.
