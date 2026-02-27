---
source_url: "https://learn.microsoft.com/en-us/rest/api/azure/devops/wit/work-items/get-work-item?view=azure-devops-rest-7.2"
fetched_at: "2026-02-26T10:00:00Z"
title: "Work Items - Get Work Item - REST API (Azure DevOps) | Microsoft Learn"
site: "ado-rest"
content_hash: "sha256:abc123"
extractor: "copy_markdown"
---

# Work Items - Get Work Item

- Service:
    - Work Item Tracking

- API Version:
    - 7.2

Returns a single work item.

```http
GET https://dev.azure.com/{organization}/{project}/_apis/wit/workitems/{id}?api-version=7.2
```

With optional parameters:

```http
GET https://dev.azure.com/{organization}/{project}/_apis/wit/workitems/{id}?$expand={$expand}&$fields={$fields}&asOf={asOf}&api-version=7.2
```

## URI Parameters

| Name | In | Required | Type | Description |
| --- | --- | --- | --- | --- |
| organization | path | True | string | The name of the Azure DevOps organization. |
| project | path | True | string | Project ID or project name. |
| id | path | True | integer | The work item id. |
| api-version | query | True | string | Version of the API to use. |
| $expand | query | | WorkItemExpand | The expand parameters for work item attributes. |
| $fields | query | | string | Comma-separated list of requested fields. |
| asOf | query | | string | AsOf UTC date time string. |

## Responses

| Name | Type | Description |
| --- | --- | --- |
| 200 OK | WorkItem | successful operation |

## Examples

### Get a work item

#### Sample Request

```http
GET https://dev.azure.com/fabrikam/_apis/wit/workitems/309?api-version=7.2
```

#### Sample Response

```json
{
  "id": 309,
  "rev": 1,
  "fields": {
    "System.AreaPath": "fabrikam",
    "System.TeamProject": "fabrikam",
    "System.WorkItemType": "Bug",
    "System.State": "Active",
    "System.Title": "Customer can sign in using their Microsoft Account"
  },
  "url": "https://dev.azure.com/fabrikam/_apis/wit/workitems/309"
}
```

## Security

### oauth2

Scopes:

| Name | Description |
| --- | --- |
| vso.work | Grants the ability to read work items, queries, boards, area and iteration paths. |
