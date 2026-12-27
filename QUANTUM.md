# Quantum-API 本地开发说明

本仓库基于 [New API v1.0.0-rc.53](https://github.com/QuantumNous/new-api/tree/v1.0.0-rc.53) 建立独立的 Git 历史。根目录保留上游源码、版权信息、[LICENSE](LICENSE)、[NOTICE](NOTICE) 和 [第三方许可](THIRD-PARTY-LICENSES.md)。扩展按原有部署结构整理在 [custom](custom/) 中。上游的安装和构建说明见 [README](README.md)。

**只构建根目录的 New API 不会加载这些扩展。** 扩展由独立服务、Nginx 路由和数据库配置共同提供。仓库不含生产数据库、账号、客户订单、二维码、证书、SSH 私钥或代理凭据。没有自动连接或修改线上环境的步骤。

## 功能和入口

| 功能 | 文件 | 运行方式 |
| --- | --- | --- |
| 充值、核款、查单 | [钱包服务](custom/wallet/) 和 [前端](custom/frontend/wallet.js) | 5090 本机 13001，独立 PostgreSQL 模式和 Redis 缓存失效逻辑。详见[操作说明](custom/wallet/使用说明.md) |
| 账号登录限流 | [auth-guard](custom/auth-guard/) | 边缘 Nginx 通过 Unix 套接字转发密码登录请求 |
| 令牌分组校验 | [group-guard](custom/group-guard/) | 13002 校验写入请求，通过本机 13000 查询当前用户的可用分组 |
| 模型展示 | [catalog.json](custom/catalog.json) 和 [build.py](custom/frontend/build.py) | 记录中文简介、标签、推荐顺序、人民币价格参数、渠道和授权配置。前端显示受限分组和医疗预览 |
| OpenAI 出口 | [openai-egress](custom/openai-egress/) | 网关经专用出口转发到指定 HTTPS 代理。需填入独立的内部令牌、上游密钥、代理密码、证书及指纹 |
| 网关与 P40 | [deploy](custom/deploy/) | 基础 Compose 示例固定原镜像摘要，附加示例提供两条 SSH 隧道。开发新版本需自行指定本地构建的镜像 |
| 入口 | [listener.conf.example](custom/edge/listener.conf.example) | 依赖外围 TLS、回环端口转发、静态脚本和 systemd 服务。文件是 Nginx 的 http 配置片段 |

## 本地验证

在仓库根目录运行下列命令。第一项需要 Python 3.10+ 与 Node.js，第二项需要 Go 1.26+，第三项需要 Flask 和 requests。不会调用线上模型或提交付款。

~~~powershell
python custom/verify.py
go -C custom/auth-guard test ./...
python custom/group-guard/test_guard.py
~~~

前端分组覆盖使用 rc.53 的两个原始 JS 分块，保存在 custom/frontend/rc53。入口文件名绑定 index.b8a8158928.js。修改模型预览或分组说明后运行 python custom/frontend/build.py，更新 Nginx 示例中的脚本别名（取脚本 SHA-256 前 12 位），再执行检查。升级 New API 时需重新核对入口、分块、页面结构、登录和令牌接口。

## 恢复到独立测试环境前

- 配置样例中的 192.0.2.10、192.0.2.21、192.0.2.22 和 proxy-user 为占位值。同步修改限流服务、钱包来源、Nginx、SSH 目标、代理和 systemd 地址白名单。Docker 网桥地址需与出口服务绑定地址一致。仅在隔离环境准备新的凭据。
- 钱包 schema.sql 用于首次初始化，需要 psql 变量 pw。与 secure.env 的 DB_SECRET 保持一致。缓存用户通过 prepare.sh 配置。请勿在已有订单库重复执行初始化。依赖清单来自原服务的 Python 3.12 wheel 文件名，出口服务独立使用系统 Python。
- catalog.json 是整理后的配置快照，不会自动写入 New API。按 channels 和 options 配置渠道及分组，按 order 与 models 配置推荐、定价和展示。检查汇率及额度单位后再测试充值。可用[只读 SQL](custom/database/verify_groups.sql)核对测试库。未包含生产用户和令牌的一次性迁移。
- 普通用户可选 default、local、openai、all，对应 6、2、8、10 款。medical 为 7 款授权模型，internal 为全部 17 款。界面预览不授予调用权限。实际授权由服务端分组配置和令牌校验控制。
- 发布前复核仓库可见性、提交邮箱和上游自带的 GitHub Actions。不要提交环境文件、数据卷、用户记录或上游密钥。

## 2026-12-27 线上版本核对

在仓库根目录运行 `python custom/verify_snapshot.py`，可以离线比对 [核对清单](custom/deploy/parity.json)。该检查使用 Git 索引、工作区文件、Python 和 Node.js。结果针对清单记录的时点，之后的线上修改需重新核对。独立开发后的变更会触发差异提示，日常开发仍可使用 `python custom/verify.py`。

- 镜像标签记录的上游提交为 `0143253591179419b6a1a374ee8e350018dd6c66`。仓库保留对应的 2,885 个文件。清单比对 Git 对象和文件模式，忽略独立扩展及本文档。
- 两台主机上选取的 24 份代码与配置按文件核对。清单使用占位地址及代理用户名，忽略文件末尾的换行。登录限流程序使用 Go 1.27.5、linux/arm64、CGO_ENABLED=0 及 `go build -trimpath -buildvcs=false -ldflags="-s -w" .`，替换示例站点地址后复编与运行进程哈希一致。
- [边缘模板](custom/edge/) 含 Nginx 主配置、监听规则、三个回环转发单元、站点服务及证书续期单元。部署时移除 .example 并按清单中的 remote 路径安装，脚本需要执行权限。证书脚本依赖已配置的 ACME 账号、私钥及已有证书。测试环境应单独准备这些文件，切勿连接生产隧道。
- [钱包服务](custom/wallet/na-receipts.service) 通过 NA_LIVE=yes 启动缓存失效重试线程。线上启用了微信、支付宝两个渠道。全新库保持收款关闭，需自行配置收款码、客服信息，在适用时由运营者完成合规确认。5 档金额、数据库记账函数、触发器和索引已核对。没有在生产环境下单、审批、转账或调用计费模型。
- [模型配置](custom/catalog.json) 记录 6 个渠道的非密钥字段、17 款模型的展示与计费信息、29 个非合规确认配置项。线上 54 条有效路由与渠道的模型和分组组合一致。vip、svip 仅保留倍率。匿名价格接口返回 10 款通用模型，另有 7 款医疗模型由页面展示受限预览。账号和令牌的实际授权留在数据库中。
- 恢复时需按目标环境重新设置 ServerAddress、通行密钥来源、旧令牌退役日期、渠道密钥及容器网段。配置快照供比对，未提供覆盖生产数据库的导入命令。独立扩展和运行时配置仍需分别安装。本次未对新机器做完整恢复或真实支付验收。
