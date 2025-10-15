from typing import Optional, Dict, Any, List, Tuple
import requests
import viktor as vkt

AEC_GRAPHQL_URL = "https://developer.api.autodesk.com/aec/graphql"


class Parametrization(vkt.Parametrization):
    text = vkt.Text("# All Categories, counts")
    revit_file = vkt.AutodeskFileField("Select Revit File", oauth2_integration="aps-integration-viktor")
    region = vkt.OptionField("Select Region", ["US", "EMEA", "AUS"], default="US")


class Controller(vkt.Controller):
    parametrization = Parametrization

    def execute_graphql(
        self,
        query: str,
        token: str,
        region: str,
        variables: Optional[Dict[str, Any]] = None,
        timeout: int = 60,
    ) -> Dict[str, Any]:
        headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json", "Region": region}
        payload = {"query": query, "variables": variables or {}}
        resp = requests.post(AEC_GRAPHQL_URL, headers=headers, json=payload, timeout=timeout)
        if resp.status_code != 200:
            raise RuntimeError(f"HTTP {resp.status_code}: {resp.text}")
        body = resp.json()
        if body.get("errors"):
            raise RuntimeError(f"GraphQL errors: {body['errors']}")
        return body.get("data", {})

    # ---------------- Utilities ----------------
    def version_to_lineage(self, version_urn: str) -> str:
        base = version_urn.split("?", 1)[0]
        return base.replace("fs.file:vf.", "dm.lineage:")

    def find_element_group_by_hub_rsql(self, token: str, region: str, lineage_urn: str) -> Optional[str]:
        hubs_q = "query { hubs { results { id } } }"
        hubs_data = self.execute_graphql(hubs_q, token, region)
        hub_results = (hubs_data.get("hubs") or {}).get("results") or []
        if not hub_results:
            return None

        eg_q = """
        query ($hubId: ID!, $filter: ElementGroupFilterInput) {
          elementGroupsByHub(hubId: $hubId, filter: $filter) {
            results { id name }
          }
        }
        """
        rsql = f"metadata.fileUrn=='{lineage_urn}'"
        for hub in hub_results:
            hub_id = hub.get("id")
            if not hub_id:
                continue
            try:
                data = self.execute_graphql(eg_q, token, region, {"hubId": hub_id, "filter": {"query": rsql}})
            except Exception:
                continue
            results = (data.get("elementGroupsByHub") or {}).get("results") or []
            if results:
                return results[0]["id"]
        return None

    # ---------------- Structural Framing, minimal properties ----------------
    ELEMENTS_FRAMING_SIMPLE_QUERY = """
    query FramingLenMin(
      $elementGroupId: ID!,
      $filter: ElementFilterInput!,
      $cursor: String,
      $elemLimit: Int!,
      $propNames: [String!]!
    ) {
      elementsByElementGroup(
        elementGroupId: $elementGroupId,
        filter: $filter,
        pagination: { cursor: $cursor, limit: $elemLimit }
      ) {
        pagination { cursor }
        results {
          id
          properties(
            filter: { names: $propNames },
            pagination: { limit: 10 }
          ) {
            results {
              name
              value
              definition { units { name } }
            }
          }
        }
      }
    }
    """

    def fetch_structural_framing(self, element_group_id: str, token: str, region: str) -> List[Dict[str, Any]]:
        out: List[Dict[str, Any]] = []
        cursor: Optional[str] = None
        rsql = "property.name.category=='Structural Framing' and 'property.name.Element Context'==Instance"
        prop_names = ["Family Name", "Cut Length", "Length"]

        while True:
            vars_ = {
                "elementGroupId": element_group_id,
                "filter": {"query": rsql},
                "cursor": cursor,
                "elemLimit": 500,
                "propNames": prop_names,
            }
            data = self.execute_graphql(self.ELEMENTS_FRAMING_SIMPLE_QUERY, token, region, vars_)
            blk = data.get("elementsByElementGroup") or {}
            out.extend(blk.get("results") or [])
            cursor = (blk.get("pagination") or {}).get("cursor")
            if not cursor:
                break
        return out

    def sum_framing_length_by_family_simple(
        self,
        element_group_id: str,
        token: str,
        region: str,
    ) -> Tuple[List[List[Any]], float, Optional[str]]:
        elems = self.fetch_structural_framing(element_group_id, token, region)
        if not elems:
            raise vkt.UserError("No Structural Framing instances found")

        per_family: Dict[str, float] = {}
        unit_seen: Optional[str] = None
        missing = 0

        for el in elems:
            props = (el.get("properties") or {}).get("results") or []
            # Build a quick name map for direct access
            pm = {p.get("name"): p for p in props if isinstance(p, dict) and p.get("name")}
            fam_label = str((pm.get("Family Name") or {}).get("value") or "(Unknown Family)")

            length_prop = pm.get("Cut Length") or pm.get("Length")
            if not length_prop:
                missing += 1
                continue

            length_val = length_prop.get("value")
            if length_val is None:
                missing += 1
                continue

            if unit_seen is None:
                unit_seen = (((length_prop.get("definition") or {}).get("units")) or {}).get("name")

            per_family[fam_label] = per_family.get(fam_label, 0.0) + float(length_val)

        if not per_family and missing > 0:
            raise vkt.UserError("No measurable length found in Structural Framing properties")

        rows = [[fam, total] for fam, total in per_family.items()]
        rows.sort(key=lambda r: str(r[0]).lower())
        grand = sum(total for _, total in rows)
        return rows, grand, unit_seen

    @vkt.TableView("Structural Framing, total length by Family", duration_guess=20)
    def framing_length_by_family(self, params, **kwargs):
        if not params.revit_file:
            raise vkt.UserError("Please select a Revit file from ACC")

        integration = vkt.external.OAuth2Integration("aps-integration-viktor")
        token = integration.get_access_token()

        latest = params.revit_file.get_latest_version(token)
        lineage_urn = self.version_to_lineage(latest.urn)
        element_group_id = self.find_element_group_by_hub_rsql(token, params.region, lineage_urn)
        if not element_group_id:
            raise vkt.UserError("Could not find element group for the selected file")

        rows, grand, unit_name = self.sum_framing_length_by_family_simple(element_group_id, token, params.region)


        headers = [
            vkt.TableHeader("Family", align="left"),
            vkt.TableHeader(f"Total Length [{unit_name}]", align="right"),
        ]
        return vkt.TableResult(rows, column_headers=headers