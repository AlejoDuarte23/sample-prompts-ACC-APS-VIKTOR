from typing import Tuple, Optional, Dict, Any, List
import re
import requests
import viktor as vkt
import plotly.graph_objects as go
from collections import Counter

AEC_GRAPHQL_URL = "https://developer.api.autodesk.com/aec/graphql"

# Query for fetching pipe elements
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
            name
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

# Common property names for pipes
PIPE_DIAMETER_PROPS = ["Diameter", "Nominal Diameter"]
PIPE_LENGTH_PROPS = ["Length", "Centerline Length", "Curve Length"]
PIPE_FAMILY_PROPS = ["Family Name", "Family"]
PIPE_TYPE_PROPS = ["Type", "Type Name"]


class Parametrization(vkt.Parametrization):
    # Header text
    header = vkt.Text("# Revit Pipe Filter Application")
    
    # Revit file selection
    revit_file = vkt.AutodeskFileField(
        "Select Revit File",
        oauth2_integration="aps-integration-viktor"
    )
    
    # Region selection
    region = vkt.OptionField(
        "Select Region", 
        ["US", "EMEA", "AUS"], 
        default="US"
    )
    
    # Diameter filter input (in mm)
    min_diameter = vkt.NumberField(
        "Minimum Diameter", 
        default=200, 
        min=0, 
        suffix="mm",
        description="Filter pipes with diameter greater than this value"
    )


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
        """Execute a GraphQL query against the Autodesk AEC API"""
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
        """Extract Data Management project id from the file URL"""
        m = re.search(r"/projects/([^/]+)/", url)
        if not m:
            raise vkt.UserError("Could not extract project ID from file URL")
        return m.group(1)

    def version_to_lineage(self, version_urn: str) -> str:
        """Convert version URN to lineage URN: fs.file:vf.XYZ?version=N -> dm.lineage:XYZ"""
        base = version_urn.split("?", 1)[0]
        return base.replace("fs.file:vf.", "dm.lineage:")

    def find_element_group_by_hub_rsql(
        self, token: str, region: str, lineage_urn: str
    ) -> Optional[str]:
        """Find element group ID by searching through hubs using RSQL filter"""
        # Get all hubs
        hubs_q = "query { hubs { results { id } } }"
        hubs_data = self.execute_graphql(hubs_q, token, region)
        hub_results = (hubs_data.get("hubs") or {}).get("results") or []
        
        if not hub_results:
            return None

        # Query for element groups in each hub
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
                data = self.execute_graphql(
                    eg_q, token, region, {"hubId": hub_id, "filter": {"query": rsql}}
                )
            except Exception:
                continue
            
            results = (data.get("elementGroupsByHub") or {}).get("results") or []
            if results:
                return results[0]["id"]
        
        return None

    def get_property_value(self, properties: List[Dict[str, Any]], prop_names: List[str]) -> Optional[Any]:
        """Get the first available property value from a list of property names"""
        prop_map = {p.get("name"): p for p in properties if isinstance(p, dict) and p.get("name")}
        
        for name in prop_names:
            if name in prop_map and prop_map[name].get("value") is not None:
                return prop_map[name].get("value")
        return None

    def fetch_pipes_instances(
        self, element_group_id: str, token: str, region: str, filter_obj: str
    ) -> list:
        """Fetch all pipe instances with family, type, diameter and length properties"""
        prop_names = list({
            *PIPE_FAMILY_PROPS, 
            *PIPE_TYPE_PROPS,
            *PIPE_DIAMETER_PROPS, 
            *PIPE_LENGTH_PROPS
        })
        
        rows, cursor = [], None
        
        while True:
            vars_ = {
                "elementGroupId": element_group_id,
                "filter": {"query": filter_obj},
                "cursor": cursor,
                "elemLimit": 500,
                "propNames": prop_names,
            }
            
            data = self.execute_graphql(ELEMENTS_PIPES_QUERY, token, region, vars_)
            blk = data.get("elementsByElementGroup") or {}
            rows.extend(blk.get("results") or [])
            
            cursor = (blk.get("pagination") or {}).get("cursor")
            if not cursor:
                break
        
        return rows

    @vkt.AutodeskView("3D Model Viewer", duration_guess=10)
    def view_revit_model(self, params, **kwargs):
        """Display the selected Revit model in 3D viewer"""
        # Check if Revit file is selected
        if not params.revit_file:
            raise vkt.UserError("Please select a Revit file to view the model")
        
        # Get OAuth2 integration and access token
        integration = vkt.external.OAuth2Integration("aps-integration-viktor")
        token = integration.get_access_token()
        
        return vkt.AutodeskResult(params.revit_file, access_token=token)

    @vkt.TableView("Filtered Pipes", duration_guess=30)
    def display_filtered_pipes(self, params, **kwargs):
        """Display a table of pipe elements filtered by minimum diameter"""
        # Check if Revit file is selected
        if not params.revit_file:
            raise vkt.UserError("Please select a Revit file")
        
        # Get OAuth2 integration and access token
        integration = vkt.external.OAuth2Integration("aps-integration-viktor")
        token = integration.get_access_token()
        
        # Get file information
        url = params.revit_file.url
        latest = params.revit_file.get_latest_version(token)
        version_urn = latest.urn
        lineage_urn = self.version_to_lineage(version_urn=version_urn)
        
        # Find element group ID
        element_group_id = self.find_element_group_by_hub_rsql(
            token=token, region=params.region, lineage_urn=lineage_urn
        )
        
        if not element_group_id:
            raise vkt.UserError("Could not find element group for the selected Revit file")
        
        # Convert diameter from mm to m (Revit internal units)
        diameter_m = params.min_diameter / 1000
        
        # Build filter query for pipes with diameter greater than input value
        filter_obj = (
            f"'property.name.category'=='Pipes' and "
            f"'property.name.Element Context'==Instance and "
            f"'property.name.Diameter'>{diameter_m}"
        )
        
        # Fetch pipe elements
        vkt.progress_message("Fetching pipe elements from Revit model...")
        elements = self.fetch_pipes_instances(element_group_id, token, params.region, filter_obj)
        
        # Process elements and build table data
        table_data = []
        
        for element in elements:
            properties = (element.get("properties") or {}).get("results") or []
            
            # Extract properties
            family = self.get_property_value(properties, PIPE_FAMILY_PROPS) or "Unknown Family"
            element_name = element.get("name", "Unknown Name")
            diameter_value = self.get_property_value(properties, PIPE_DIAMETER_PROPS)
            length_value = self.get_property_value(properties, PIPE_LENGTH_PROPS)
            
            # Convert values to display units (m to mm for diameter and length)
            diameter_mm = round(diameter_value * 1000, 1) if diameter_value else "N/A"
            length_mm = round(length_value * 1000, 1) if length_value else "N/A"
            
            table_data.append([
                element.get("id", "Unknown ID"),
                family,
                element_name,
                diameter_mm,
                length_mm
            ])
        
        # Create table headers
        headers = [
            vkt.TableHeader("Element ID", align="left"),
            vkt.TableHeader("Family", align="left"),
            vkt.TableHeader("Name", align="left"),
            vkt.TableHeader("Diameter (mm)", align="right"),
            vkt.TableHeader("Length (mm)", align="right")
        ]
        
        if not table_data:
            # Show empty table with message
            table_data = [["No pipes found matching the diameter criteria", "", "", "", ""]]
        
        return vkt.TableResult(
            table_data,
            column_headers=headers,
            enable_sorting_and_filtering=True
        )
        
    @vkt.PlotlyView("Pipe Distribution Chart", duration_guess=30)
    def display_pipe_distribution(self, params, **kwargs):
        """Display a pie chart showing the distribution of pipe elements by Name that meet the diameter criteria"""
        # Check if Revit file is selected
        if not params.revit_file:
            raise vkt.UserError("Please select a Revit file")
        
        # Get OAuth2 integration and access token
        integration = vkt.external.OAuth2Integration("aps-integration-viktor")
        token = integration.get_access_token()
        
        # Get file information
        url = params.revit_file.url
        latest = params.revit_file.get_latest_version(token)
        version_urn = latest.urn
        lineage_urn = self.version_to_lineage(version_urn=version_urn)
        
        # Find element group ID
        element_group_id = self.find_element_group_by_hub_rsql(
            token=token, region=params.region, lineage_urn=lineage_urn
        )
        
        if not element_group_id:
            raise vkt.UserError("Could not find element group for the selected Revit file")
        
        # Convert diameter from mm to m (Revit internal units)
        diameter_m = params.min_diameter / 1000
        
        # Build filter query for pipes with diameter greater than input value
        filter_obj = (
            f"'property.name.category'=='Pipes' and "
            f"'property.name.Element Context'==Instance and "
            f"'property.name.Diameter'>{diameter_m}"
        )
        
        # Fetch pipe elements
        vkt.progress_message("Fetching pipe elements for chart visualization...")
        elements = self.fetch_pipes_instances(element_group_id, token, params.region, filter_obj)
        
        if not elements:
            # Create empty chart with message
            fig = go.Figure()
            fig.add_annotation(
                text=f"No pipes found with diameter > {params.min_diameter}mm",
                xref="paper", yref="paper",
                x=0.5, y=0.5, xanchor='center', yanchor='middle',
                showarrow=False, font=dict(size=16)
            )
            fig.update_layout(
                title=f"Pipe Distribution by Name (Diameter > {params.min_diameter}mm)",
                showlegend=False
            )
            return vkt.PlotlyResult(fig)
        
        # Extract pipe names and count occurrences
        pipe_names = []
        for element in elements:
            element_name = element.get("name", "Unknown Name")
            pipe_names.append(element_name)
        
        # Count occurrences of each pipe name
        name_counts = Counter(pipe_names)
        
        # Prepare data for pie chart
        labels = list(name_counts.keys())
        values = list(name_counts.values())
        total_count = sum(values)
        
        # Calculate percentages for hover text
        percentages = [round((value / total_count) * 100, 1) for value in values]
        
        # Create pie chart
        fig = go.Figure(data=[
            go.Pie(
                labels=labels,
                values=values,
                textinfo='label+percent',
                textposition='auto',
                hovertemplate='<b>%{label}</b><br>' +
                             'Count: %{value}<br>' +
                             'Percentage: %{percent}<br>' +
                             '<extra></extra>',
                marker=dict(
                    line=dict(color='#FFFFFF', width=2)
                )
            )
        ])
        
        fig.update_layout(
            title=f"Distribution of Pipe Elements by Name<br><sub>Pipes with diameter > {params.min_diameter}mm (Total: {total_count} elements)</sub>",
            font=dict(size=12),
            showlegend=True,
            legend=dict(
                orientation="v",
                yanchor="middle",
                y=0.5,
                xanchor="left",
                x=1.05
            ),
            margin=dict(l=20, r=150, t=80, b=20)
        )
        
        return vkt.PlotlyResult(fig)