
from typing import Tuple, Optional, Dict, Any, List
import re
import requests
import viktor as vkt
import plotly.graph_objects as go

AEC_GRAPHQL_URL = "https://developer.api.autodesk.com/aec/graphql"


class Parametrization(vkt.Parametrization):
    text = vkt.Text("# Revit Categories Takeoff")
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
        """Find element group ID by searching through hubs using RSQL metadata.fileUrn"""
        # Get all hubs
        hubs_q = "query { hubs { results { id } } }"
        hubs_data = self.execute_graphql(hubs_q, token, region)
        hub_results = (hubs_data.get("hubs") or {}).get("results") or []
        
        if not hub_results:
            return None

        # Query for element groups using RSQL filter
        eg_q = """
        query ($hubId: ID!, $filter: ElementGroupFilterInput) {
            elementGroupsByHub(hubId: $hubId, filter: $filter) {
                results { id name }
            }
        }
        """
        
        rsql = f"metadata.fileUrn=='{lineage_urn}'"  # RSQL filter for file URN
        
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

    def get_distinct_property_values_by_name(
        self,
        element_group_id: str,
        token: str,
        region: str,
        property_name: str,
        filter_obj: Optional[Dict[str, Any]] = None,
        limit: int = 200,
    ) -> List[Dict[str, Any]]:
        """Get distinct property values for a given property name in an element group"""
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
        
        return out

    @vkt.AutodeskView("Model Viewer", duration_guess=10)
    def display_model_viewer(self, params, **kwargs):
        """Display the selected Revit model in 3D viewer"""
        if not params.revit_file:
            raise vkt.UserError("Please select a Revit file")
        
        # Get OAuth2 access token
        integration = vkt.external.OAuth2Integration("aps-integration-viktor")
        token = integration.get_access_token()
        
        return vkt.AutodeskResult(params.revit_file, access_token=token)

    @vkt.TableView("Categories Takeoff", duration_guess=30)
    def display_categories_takeoff(self, params, **kwargs):
        """Display a table of all categories with their counts (filtered to show only count > 2)"""
        if not params.revit_file:
            raise vkt.UserError("Please select a Revit file")
        
        # Get OAuth2 access token
        integration = vkt.external.OAuth2Integration("aps-integration-viktor")
        token = integration.get_access_token()
        
        # Get file information
        url = params.revit_file.url
        latest = params.revit_file.get_latest_version(token)
        version_urn = latest.urn
        lineage_urn = self.version_to_lineage(version_urn=version_urn)
        
        # Find the element group ID
        element_group_id = self.find_element_group_by_hub_rsql(
            token=token, region=params.region, lineage_urn=lineage_urn
        )
        
        if not element_group_id:
            raise vkt.UserError("Could not find element group for the selected Revit file")
        
        # Get all category names with counts
        categories = self.get_distinct_property_values_by_name(
            element_group_id, token, params.region, "Category", None, limit=500
        )
        
        # Filter categories with count > 2 and prepare table data
        filtered_data = []
        for category in categories:
            count = category.get("count", 0)
            if count > 2:
                category_name = category.get("value", "Unknown")
                filtered_data.append([category_name, count])
        
        # Sort by count (descending) for better readability
        filtered_data.sort(key=lambda x: x[1], reverse=True)
        
        if not filtered_data:
            filtered_data = [["No categories found with count > 2", 0]]
        
        return vkt.TableResult(
            filtered_data,
            column_headers=[
                vkt.TableHeader("Category", align="left"),
                vkt.TableHeader("Count", align="right")
            ]
        )

    @vkt.TableView("Wall Families Table", duration_guess=30)
    def display_wall_families_table(self, params, **kwargs):
        """Display a table showing wall families with their counts"""
        if not params.revit_file:
            raise vkt.UserError("Please select a Revit file")
        
        # Get OAuth2 access token
        integration = vkt.external.OAuth2Integration("aps-integration-viktor")
        token = integration.get_access_token()
        
        # Get file information
        url = params.revit_file.url
        latest = params.revit_file.get_latest_version(token)
        version_urn = latest.urn
        lineage_urn = self.version_to_lineage(version_urn=version_urn)
        
        # Find the element group ID
        element_group_id = self.find_element_group_by_hub_rsql(
            token=token, region=params.region, lineage_urn=lineage_urn
        )
        
        if not element_group_id:
            raise vkt.UserError("Could not find element group for the selected Revit file")
        
        # Create filter to only get elements in the "Walls" category
        walls_filter = {
            "query": "'property.name.Category'=='Walls'"  # RSQL filter for Walls category
        }
        
        # Get all family names within the Walls category
        wall_families = self.get_distinct_property_values_by_name(
            element_group_id, token, params.region, "Family", walls_filter, limit=500
        )
        
        if not wall_families:
            table_data = [["No wall families found in the model", 0]]
        else:
            # Prepare table data with family names and counts
            table_data = []
            for family in wall_families:
                family_name = family.get("value", "Unknown Family")
                count = family.get("count", 0)
                table_data.append([family_name, count])
            
            # Sort by count (descending) for better readability
            table_data.sort(key=lambda x: x[1], reverse=True)
        
        return vkt.TableResult(
            table_data,
            column_headers=[
                vkt.TableHeader("Wall Family", align="left"),
                vkt.TableHeader("Count", align="right")
            ]
        )

    @vkt.PlotlyView("Wall Families Distribution", duration_guess=30)
    def display_wall_families_pie_chart(self, params, **kwargs):
        """Display a pie chart showing the distribution of families within the Walls category"""
        if not params.revit_file:
            raise vkt.UserError("Please select a Revit file")
        
        # Get OAuth2 access token
        integration = vkt.external.OAuth2Integration("aps-integration-viktor")
        token = integration.get_access_token()
        
        # Get file information
        url = params.revit_file.url
        latest = params.revit_file.get_latest_version(token)
        version_urn = latest.urn
        lineage_urn = self.version_to_lineage(version_urn=version_urn)
        
        # Find the element group ID
        element_group_id = self.find_element_group_by_hub_rsql(
            token=token, region=params.region, lineage_urn=lineage_urn
        )
        
        if not element_group_id:
            raise vkt.UserError("Could not find element group for the selected Revit file")
        
        # Create filter to only get elements in the "Walls" category
        walls_filter = {
            "query": "'property.name.Category'=='Walls'"  # RSQL filter for Walls category
        }
        
        # Get all family names within the Walls category
        wall_families = self.get_distinct_property_values_by_name(
            element_group_id, token, params.region, "Family", walls_filter, limit=500
        )
        
        if not wall_families:
            # Create a simple message chart if no wall families found
            fig = go.Figure()
            fig.add_annotation(
                text="No wall families found in the model",
                xref="paper", yref="paper",
                x=0.5, y=0.5, xanchor='center', yanchor='middle',
                showarrow=False,
                font=dict(size=16)
            )
            fig.update_layout(
                title="Wall Families Distribution",
                showlegend=False,
                xaxis=dict(visible=False),
                yaxis=dict(visible=False)
            )
            return vkt.PlotlyResult(fig)
        
        # Extract family names and counts
        family_names = []
        family_counts = []
        
        for family in wall_families:
            family_name = family.get("value", "Unknown Family")
            count = family.get("count", 0)
            family_names.append(family_name)
            family_counts.append(count)
        
        # Create pie chart
        fig = go.Figure(data=[
            go.Pie(
                labels=family_names,
                values=family_counts,
                hole=0.3,  # Creates a donut chart for better visual appeal
                textinfo='label+percent',
                textposition='outside',
                hovertemplate='<b>%{label}</b><br>Count: %{value}<br>Percentage: %{percent}<extra></extra>'
            )
        ])
        
        # Update layout
        fig.update_layout(
            title={
                'text': "Distribution of Wall Families",
                'x': 0.5,
                'xanchor': 'center',
                'font': {'size': 18}
            },
            showlegend=True,
            legend=dict(
                orientation="v",
                yanchor="middle",
                y=0.5,
                xanchor="left",
                x=1.05
            ),
            margin=dict(l=20, r=150, t=60, b=20),
            height=600
        )
        
        return vkt.PlotlyResult(fig)