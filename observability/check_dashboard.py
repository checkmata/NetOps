"""Check the provisioned Grafana dashboard after a live --services demonstration."""
import json
from urllib.parse import urlencode
from urllib.request import urlopen


def get(path):
    with urlopen("http://127.0.0.1:3300/api/" + path, timeout=25) as response:
        return json.load(response)


def main():
    panels = get("dashboards/uid/netops-live")["dashboard"]["panels"]
    assert {p["id"] for p in panels} == {1, 2, 3, 4}
    for panel in panels:
        uid = panel["datasource"]["uid"]
        endpoint = {"prom": "prom/api/v1/query", "loki": "loki/loki/api/v1/query_range"}[uid]
        params = {"query": panel["targets"][0]["expr"]}
        if uid == "loki":
            params["since"] = "30m"
        response = get("datasources/proxy/uid/" + endpoint + "?" + urlencode(params))
        rows = response["data"]["result"]
        assert rows, panel["title"]
        if uid == "prom":
            assert float(rows[0]["value"][1]) >= 1
        if panel["id"] == 2:
            phases = {}
            for row in rows:
                run = row["stream"]["run"]
                for _, line in row["values"]:
                    phases.setdefault(run, set()).add(line)
            expected = {"baseline | primary | insufficient | aucune cause retenue",
                        "failover | backup | probable | primary_admin_down",
                        "restored | primary | insufficient | aucune cause retenue"}
            assert any(expected <= lines for lines in phases.values()), "Incomplete run"
        if panel["id"] == 4:
            assert any("primary_admin_down" in line and " s" in line
                       for row in rows for _, line in row["values"])
        print("PASS", panel["title"])


if __name__ == "__main__":
    main()
