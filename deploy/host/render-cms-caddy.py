"""Подставить публичный origin и постоянные пути стека CMS в шаблон Caddy."""

import argparse
from pathlib import Path
from urllib.parse import urlsplit


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("origin", help="Публичный HTTPS origin без пути")
    edge = parser.add_mutually_exclusive_group()
    edge.add_argument("--behind-nginx", action="store_true", help="TLS завершается на Nginx")
    edge.add_argument("--behind-cloudflare-tunnel", action="store_true", help="TLS завершается на Cloudflare")
    edge.add_argument("--behind-https-tunnel", action="store_true", help="TLS завершается на HTTPS-туннеле")
    args = parser.parse_args()
    origin = urlsplit(args.origin)
    if (
        origin.scheme != "https"
        or not origin.hostname
        or origin.username is not None
        or origin.path
        or origin.query
        or origin.fragment
        or any(char.isspace() or char in '{}#"' for char in args.origin)
    ):
        parser.error("Нужен HTTPS origin вида https://cms.example.org")

    client_ip_header = ""
    if args.behind_nginx:
        client_ip_header = "X-Real-IP"
    if args.behind_cloudflare_tunnel:
        client_ip_header = "CF-Connecting-IP"
    edge_headers = ""
    if client_ip_header:
        edge_headers = (
            f"header_up X-Forwarded-Proto https\n\theader_up X-Forwarded-For {{http.request.header.{client_ip_header}}}"
        )
    if args.behind_https_tunnel:
        edge_headers = (
            "header_up X-Forwarded-Proto {http.request.header.X-Forwarded-Proto}\n"
            "\theader_up X-Forwarded-For {http.request.remote.host}"
        )
    template = Path(__file__).with_name("Caddyfile.cms.template").read_text(encoding="utf-8")
    for key, value in {
        "SREDA_SITE_URL": f"http://{origin.hostname}" if edge_headers else args.origin,
        "EDGE_HEADERS": edge_headers,
        "CMS_API_UPSTREAM": "cms-api:8000",
        "CMS_WEB_ROOT": "/srv/cms/current",
        "SITE_ROOT": "/srv/sreda/current",
    }.items():
        template = template.replace("{{" + key + "}}", value)
    print(template, end="")


if __name__ == "__main__":
    main()
