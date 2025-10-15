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
            "Region": region,main pipes properties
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

## 2. Get Structural Element Length Schedule
The following Snippets allow you to get the length per family 
```python
# Query just once at module scope
ELEMENTS_PIPES_QUERY = """
query PipesMin(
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

# Common property names seen on Pipes
PIPE_DIAMETER_PROPS = ["Diameter", "Nominal Diameter"]
PIPE_LENGTH_PROPS   = ["Length", "Centerline Length", "Curve Length"]
PIPE_FAMILY_PROPS   = ["Family Name", "Family"]
PIPE_TYPE_PROPS     = ["Type", "Type Name"]

def get_property_value(self, properties: List[Dict[str, Any]], prop_names: List[str]) -> Optional[Any]:
	"""Get the first available property value from a list of property names"""
	prop_map = {p.get("name"): p for p in properties if isinstance(p, dict) and p.get("name")}
	for name in prop_names:
		if name in prop_map and prop_map[name].get("value") is not None:
			return prop_map[name].get("value")
	return None
	
def fetch_pipes_instances(self, element_group_id: str, token: str, region: str, filter_obj: Dict[str, Any]) -> list:
    """Return all Pipe *instances* with family, type, diameter and length properties."""
    prop_names = list({*PIPE_FAMILY_PROPS, *PIPE_TYPE_PROPS, *PIPE_DIAMETER_PROPS, *PIPE_LENGTH_PROPS})
    rows, cursor = [], None
    while True:
        vars_ = {
            "elementGroupId": element_group_id,
            "filter": filter_obj,
            "cursor": cursor,
            "elemLimit": 500,  # this endpoint supports large page sizes
            "propNames": prop_names,
        }
        data = self.execute_graphql(ELEMENTS_PIPES_QUERY, token, region, vars_)
        blk = data.get("elementsByElementGroup") or {}
        rows.extend(blk.get("results") or [])
        cursor = (blk.get("pagination") or {}).get("cursor")
        if not cursor:
            break
    return rows
```
### Filter
We can use a filter with fetch_pipes_instances. The default units are the ones set in the Revit model. For metric units (m) set in the Revit model we are testing, the user input is typically in mm. For example, to filter diameter greater than 200mm you need to convert it to m -> 0.2 and query the results. Same with length 3000mm -> 3.0 m.

Create an input field that lets the user input the diameter in mm, then convert it to m before building the filter query.

See how to make the queries. Important: mind the single quotes around property names:

```python
# Example: Filter pipes with diameter > 200mm
target_diameter = 200  # mm
diameter_m = target_diameter / 1000  # Convert mm to m

filter_obj = f"'property.name.category'=='Pipes' and 'property.name.Element Context'==Instance and 'property.name.Diameter'>{diameter_m}"
```

```python
# Example: Filter pipes with diameter > 200mm AND length > 3000mm
target_diameter = 200  # mm
target_length = 3000  # mm
diameter_m = target_diameter / 1000  # Convert mm to m
length_m = target_length / 1000  # Convert mm to m

filter_obj = f"'property.name.category'=='Pipes' and 'property.name.Element Context'==Instance and 'property.name.Diameter'>{diameter_m} and 'property.name.Length'>{length_m}"
```
Then you can retrieve the values of the query in a loop.
```python
    elements = self.fetch_pipes_instances(element_group_id, token, params.region, filter_obj)
    for element in elements:
            properties = (element.get("properties") or {}).get("results") or []
            
            # Extract properties
            family = self.get_property_value(properties, PIPE_FAMILY_PROPS) or "Unknown Family"
            diameter_value = self.get_property_value(properties, PIPE_DIAMETER_PROPS)
            length_value = self.get_property_value(properties, PIPE_LENGTH_PROPS)
```