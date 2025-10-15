## 1. Get ElementGroupId
Use this template when you want to query elements from a Revit File.
```python
from typing import Tuple, Optional, Dict, Any
import re
import requests
import viktor as vkt


AEC_GRAPHQL_URL = "https://developer.api.autodesk.com/aec/graphql"


class Parametrization(vkt.Parametrization):
    text = vkt.Text("# APC - ACC - VIKTOR - TEMPLATE")
    revit_file = vkt.AutodeskFileField("Select Revit File", oauth2_integration="aps-integration-viktor")
    region = vkt.OptionField("Select Region",["US", "EMEA", "AUS"], default="US")


class Controller(vkt.Controller):
    parametrization = Parametrization

    def execute_graphql(
        self,
        query: str,
        token: str,
        region: str,
        variables: Optional[Dict[str, Any]] = None,
        timeout: int = 30,
    ) -> Dict[str, Any]:
        headers = {
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "Region": region,
        }
        payload = {"query": query, "variables": variables or {}}
        resp = requests.post(
            AEC_GRAPHQL_URL, headers=headers, json=payload, timeout=timeout
        )
        if resp.status_code != 200:
            raise RuntimeError(f"HTTP {resp.status_code}: {resp.text}")
        body = resp.json()
        if body.get("errors"):
            raise RuntimeError(f"GraphQL errors: {body['errors']}")
        return body.get("data", {})

    def extract_project_id_from_url(self, url: str) -> str:
        """Extract Data Management project id from the file URL, expected to look like .../projects/b.xxxxx/...."""
        m = re.search(r"/projects/([^/]+)/", url)
        if not m:
            raise vkt.UserError("Could not extract project ID from file URL")
        return m.group(1)

    def version_to_lineage(self, version_urn: str) -> str:
        """fs.file:vf.XYZ?version=N -> dm.lineage:XYZ"""
        base = version_urn.split("?", 1)[0]
        return base.replace("fs.file:vf.", "dm.lineage:")

    def find_element_group_by_hub_rsql(
        self, token: str, region: str, lineage_urn: str
    ) -> Tuple[Optional[str], Dict[str, Any]]:
        """
        Your working method, narrowed to what matters:
        1) list hubs,
        2) for each hub, query elementGroupsByHub with RSQL metadata.fileUrn alone.
        """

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
        rsql = f"metadata.fileUrn=='{lineage_urn}'"  # must be used alone
        for hub in hub_results:
            hub_id = hub.get("id")
            if not hub_id:
                continue
            try:
                data = self.execute_graphql(
                    eg_q, token, region, {"hubId": hub_id, "filter": {"query": rsql}}
                )
            except Exception:
                continue
            results = (data.get("elementGroupsByHub") or {}).get("results") or []
            if results:
                return results[0]["id"]

        return None
    # This table view can be omitted when creating the app is jus and example. Include it if the user ask about it!
    @vkt.TableView("ElementGroupId", duration_guess=30)
    def display_element_group_id(self, params, **kwargs):
        integration = vkt.external.OAuth2Integration("aps-integration-viktor")
        token = integration.get_access_token()

        # URL, project id, region
        url = params.revit_file.url
        latest = params.revit_file.get_latest_version(token)
        version_urn = latest.urn
        lineage_urn = self.version_to_lineage(version_urn=version_urn)
        elementgroupId = self.find_element_group_by_hub_rsql(token=token, region=params.region, lineage_urn=lineage_urn)
        data = [
            [elementgroupId, version_urn, url]
        ]
        return vkt.TableResult(
            data,
            column_headers=["ElementGroupId", "Version URN", "URL"]
```

## 2. Distinct Property Values
The following helper helps to create a take off of the Categories in the Revit file with filters.
```python
def get_distinct_property_values_by_name(
    self,
    element_group_id: str,
    token: str,
    region: str,
    property_name: str,
    filter_obj: Optional[Dict[str, Any]] = None,
    limit: int = 200,
) -> List[Dict[str, Any]]:
    query = """
    query GetDistinctValuesByName(
      $elementGroupId: ID!,
      $name: String!,
      $filter: ElementFilterInput,
      $limit: Int
    ) {
      distinctPropertyValuesInElementGroupByName(
        elementGroupId: $elementGroupId,
        name: $name,
        filter: $filter
      ) {
        results {
          values(limit: $limit) {
            value
            count
          }
        }
      }
    }
    """
    variables = {
        "elementGroupId": element_group_id,
        "name": property_name,
        "filter": filter_obj,
        "limit": limit,
    }
    data = self.execute_graphql(query, token, region, variables)
    block = data.get("distinctPropertyValuesInElementGroupByName") or {}
    results = block.get("results") or []
    out: List[Dict[str, Any]] = []
    for r in results:
        out.extend(r.get("values") or [])
    return out# Example: Get all family names for Doors category

```

Then you can use it like:

```python
    filter_obj = {"query": "'property.name.Category'=='Doors'"}

    # Try Family Name first, then Family as fallback
    families = self.get_distinct_property_values_by_name(
        element_group_id, token, params.region, "Family Name", filter_obj=filter_obj, limit=200
    )
```

```python
# All category names with counts, no filter
categories = self.get_distinct_property_values_by_name(
    element_group_id, token, region, "Category", None, limit=500
)
# categories -> [{'value': 'Walls', 'count': 527}, ...]
```
