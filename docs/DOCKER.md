# Docker：WebUI + CLI + 后台同步

Docker 镜像包含本地 WebUI、CLI 与后台 `.strm` 同步监视器，不包含 PyQt5 桌面 GUI。发布镜像位于 GitHub Container Registry：

```text
ghcr.io/naomi032/jav-code-purifier:3.3.1
ghcr.io/naomi032/jav-code-purifier:latest
```

镜像支持 `linux/amd64` 与 `linux/arm64`，适合 x86 / arm64 NAS、Linux 服务器或 Docker Desktop。

## 1. 最重要的路径规则：宿主机与容器使用相同绝对路径

`.strm` 文件里写入的是**源视频在容器内看到的绝对路径**。为了让你在 NAS 上使用的播放器能直接打开它，必须把源目录挂载到容器内的**相同绝对路径**。例如：

```text
宿主机：       /vol1/1000/tools/cd2/media/CloudDrive/115/cloud/verified
容器内：       /vol1/1000/tools/cd2/media/CloudDrive/115/cloud/verified

宿主机目标：   /vol1/1000/tools/SA/adult/verified
容器内目标：   /vol1/1000/tools/SA/adult/verified
```

生成的 `.strm` 内容仍为 `/vol1/1000/tools/cd2/media/CloudDrive/115/cloud/verified/.../作品.mp4`，与 Windows 发布版生成的路径一致。**不要**把源挂载到 `/media/source` 这类不同路径，否则生成的 `.strm` 会指向容器内部路径，宿主机播放器无法使用。

如果源目录有多套，需要在 Compose 中为每个源根目录添加一条同路径挂载；然后就可以在 WebUI「同步」页中分别建立映射。目标目录同理。

## 2. 使用 Docker Compose（推荐）

仓库根目录提供 [docker-compose.yml](../docker-compose.yml) 和 [.env.example](../.env.example)：

```bash
cp .env.example .env
# 编辑 .env：填写 JAVPURIFIER_SOURCE_ROOT、JAVPURIFIER_TARGET_ROOT、PUID、PGID
docker compose pull
docker compose up -d
docker compose logs -f jav-purifier
```

打开：`http://<NAS-IP>:8798/`

Compose 默认配置：

| 配置 | 默认值 | 说明 |
| --- | --- | --- |
| 发布地址 | `0.0.0.0:8798` | 可由 `.env` 的 `JAVPURIFIER_BIND` / `JAVPURIFIER_PORT` 修改；设为 `127.0.0.1` 可只允许本机或反向代理访问 |
| 配置与数据库 | `./data:/config` | SQLite 数据库、规则、历史、演员词典、同步映射与运行记录；备份此目录即可 |
| 源目录 | `JAVPURIFIER_SOURCE_ROOT` | 同路径挂载，**只读** |
| 目标目录 | `JAVPURIFIER_TARGET_ROOT` | 同路径挂载，可写；同步只改这个映射根内的内容 |
| 后台轮询 | `JAVPURIFIER_SYNC_POLL_SECONDS=5` | 源目录树检查间隔 |
| 运行身份 | `PUID=1000`、`PGID=1000` | 启动脚本会先把 `/config` 的所有者改为该 UID/GID，再降权运行应用 |
| 重启策略 | `unless-stopped` | 容器退出后自动重启 |

如果宿主机上还没有这些媒体目录，请先创建；或者直接指向已有 NAS 媒体目录。为了避免 1000 用户没有写权限：

- 把 `PUID` / `PGID` 改为宿主机上拥有源、目标目录的用户（可通过 `id -u`、`id -g` 查看）；
- 或对测试目录执行 `chown -R 1000:1000 /path/to/strm-target`；
- 某些 SMB / FUSE 挂载不支持修改属主，此时可设 `PUID=0` 让应用以 root 运行（仅在可信环境使用）。

镜像内的入口脚本仅在以 root 启动时执行 `chown /config` + 降权；如果通过 `docker run --user` 指定了非 root 用户，请自行保证 `/config` 与目标目录可写，并把 `PUID` 设为该 UID。

### 2.1 不用 Compose 的最小命令

```bash
docker run -d \
  --name jav-code-purifier \
  --restart unless-stopped \
  -p 8798:8798 \
  -e PUID=1000 -e PGID=1000 \
  -v /path/to/purifier-data:/config \
  -v /vol1/1000/tools/cd2/media/CloudDrive/115/cloud/verified:/vol1/1000/tools/cd2/media/CloudDrive/115/cloud/verified:ro \
  -v /vol1/1000/tools/SA/adult/verified:/vol1/1000/tools/SA/adult/verified \
  ghcr.io/naomi032/jav-code-purifier:3.3.1
```

## 3. 网络访问与安全

- **默认只应放在可信局域网**：容器内显式监听 `0.0.0.0`，Compose 默认把 8798 发布到宿主机所有网卡。应用没有账户口令或登录页；页面里的随机会话令牌是用于阻止跨站 API 调用的会话令牌，任何能加载首页的人都会拿到它，不能代替用户认证。
- **不要直接把端口暴露到公网**。需要远程访问时，推荐使用带认证的 VPN，或在前面放一个带认证的反向代理，并把 `JAVPURIFIER_BIND=127.0.0.1`、`JAVPURIFIER_ALLOWED_HOSTS=你的域名`。
- 以 IP 直接访问（例如 `http://192.168.6.137:8798/`）在远程监听模式下自动允许。通过域名 / 反向代理访问时，`Host` 会被校验为白名单；把域名用逗号分隔加入 `JAVPURIFIER_ALLOWED_HOSTS`，否则返回 `403 bad_host`。
- 反向代理需要保留原始 `Host`（或转发为白名单中的域名）；不要把此应用挂在未认证、允许任意 Host 的公开反向代理后。
- 远程监听通过 `--host 0.0.0.0` 或 `JAVPURIFIER_HOST=0.0.0.0` 显式开启；普通本地运行默认仍是 `127.0.0.1`，只接受回环 `Host`。
- 非回环 `Host` 规则：回环主机名 / IP 始终允许；远程模式下所有 IP 字面量允许；其余 DNS 名称必须显式列入 `--allow-host` 或 `JAVPURIFIER_ALLOWED_HOSTS`。任意未白名单的 `evil.example` 仍返回 403。

## 4. 数据、更新与运维

```bash
docker compose pull            # 拉取新版本镜像
docker compose up -d           # 用新镜像重建容器
docker compose logs --tail=100 jav-purifier
docker compose ps              # 查看 healthcheck 状态
docker compose down            # 停止并删除容器；./data 与媒体目录保留
```

数据都在 `/config`（Compose 映射到 `./data`）和挂载的媒体目录中，升级镜像不会清理它们。备份时停止容器后复制 `./data` 即可；如果使用了旧 Windows 版数据，也可以把 `%LOCALAPPDATA%\JAVCodePurifier` 中的数据库复制到 `./data/purifier.db`（先停容器）。

容器内执行 CLI：

```bash
docker exec jav-code-purifier javpurifier --version
docker exec jav-code-purifier javpurifier sync list
docker exec jav-code-purifier javpurifier sync preview 1
docker exec jav-code-purifier javpurifier sync run 1 --yes
docker exec jav-code-purifier javpurifier sync notify 1
```

后台 watcher 默认随 Web 服务启动，不需要额外进程；`JAVPURIFIER_SYNC_POLL_SECONDS` 只影响源目录树的检查间隔，稳定窗口仍由每个映射的 `settle_seconds` 控制。

## 5. 本地构建镜像

```bash
docker build --build-arg VERSION=3.3.1 -t jav-code-purifier:3.3.1 .
docker run --rm jav-code-purifier:3.3.1 javpurifier --version
```

`docker-compose.yml` 同时提供 `image` 与 `build`：本机已有镜像或 `docker compose pull` 后直接使用镜像；没有镜像时 `docker compose up -d --build` 会从当前源码构建。GitHub Actions 的 [docker.yml](../.github/workflows/docker.yml) 会在 `v*` 标签推送时构建并发布 `linux/amd64` + `linux/arm64` 镜像；也可以在 Actions 页面手动指定版本号触发。

## 6. 已知边界

- 镜像不包含 PyQt5 桌面 GUI；桌面界面请使用 Windows 资源或源码安装 `.[gui]`。
- `.strm` 仍写入容器内源文件的原始绝对路径；跨系统、跨挂载点、`file://` / URL 模板转换仍不支持。
- Docker Desktop for Windows 的路径映射、SMB / FUSE 驱动的属主与权限由宿主机决定；无法写入时先检查 `PUID`/`PGID` 和目标目录权限。
- 同步的目标根必须是专用的 `.strm` 根目录；回收站 `.purifier-sync-trash` 位于目标根内，保留 30 天。
