# 整合看板測試

## 概要
- 目標：驗證 <script>alert("board")</script>
- 階段: 整合中
- repo：/fixture/repo
- 整合分支：integration
- 大腦 sid：70fe5e76-9bae-4431-924f-243114a6a905

## 工作線
| 目前工作 | 線 | 內部註記 | 分支 | 最新 commit | 下一步 | 狀態 |
| --- | --- | --- | --- | --- | --- | --- |
| [API 測試](https://fixture.invalid/review) | `build` | ignored-column | work/build | `a1b2c3d` | 驗證 A\|B | 執行中 |
| CLI 測試 | cli | ignored-column | work/cli | | 接上分支 | 等候 |

## 等你決定
| Q | 摘要 | 建議 | 線 | 狀態 |
| --- | --- | --- | --- | --- |
| Q1 | 使用者待決項目 | 採用現有 API | build | 待答 |
| Q2 | 已回答的項目 | 已採用 | cli | 已答 |
| Q3 | 已關閉的項目 | 已取消 | cli | 已關閉 |

## 交辦表
| U | 內容 | 線 | 狀態 | 證據 |
| --- | --- | --- | --- | --- |
| U1 | 驗收完成 | build | 完成 | `a1b2c3d` |
| U2 | 驗收中 | cli | 進行中 | — |
| U3 | 已放棄 | build | cancelled | — |
| U4 | 第二批待驗收 | cli | 等候 | — |

## Job 帳
| job | 線 | 開始 | 狀態 |
| --- | --- | --- | --- |
| `child` | build | 12:04 | ledger-old |
| [done](https://fixture.invalid/jobs/done) | cli | 12:05 | running |
| gone | build | 12:06 | completed |

## 其他
~~~md
## 概要
- 目標：忽略程式碼範例
~~~
這段應忽略。
