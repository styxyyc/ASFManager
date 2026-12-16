"""只读检查本机 ASF；不读取或显示 Bot 配置与凭据。"""
import json
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, ProxyHandler, build_opener


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def main() -> int:
    opener = build_opener(ProxyHandler({}), NoRedirect())

    def get(path):
        with opener.open("http://127.0.0.1:1242" + path, timeout=5) as response:
            return json.load(response)

    try:
        swagger = get("/swagger/ASF/swagger.json")
        status = get("/Api/ASF")
        bots = get("/Api/Bot/asf")
        if not status.get("Success") or not bots.get("Success"):
            print("ASF 查询未成功，请检查本机 IPC 状态。")
            return 1
        print("ASF", swagger["info"]["version"])
        for name, bot in (bots.get("Result") or {}).items():
            connected = bool(bot.get("IsConnectedAndLoggedOn"))
            farming = bool((bot.get("CardsFarmer") or {}).get("NowFarming"))
            print(f"{name}: 已登录={connected}, 卡牌挂机={farming}")
        print("实际正在运行的游戏：此查询尚不能确认。")
        return 0
    except HTTPError as error:
        print(f"ASF HTTP {error.code}；请检查 IPC 访问设置。")
    except (URLError, TimeoutError, OSError, ValueError, KeyError) as error:
        print(f"无法完成 ASF 只读查询（{type(error).__name__}）。")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
