---
source_url: "https://learn.microsoft.com/en-us/rest/api/azure/devops/wit/wiql/query-by-wiql?view=azure-devops-rest-7.2"
fetched_at: "2026-02-26T10:00:00Z"
title: "Wiql - Query By Wiql | Microsoft Learn"
site: "ado-rest"
content_hash: "sha256:ghi789"
extractor: "copy_markdown"
---

# Wiql - Query By Wiql

- Service:
    - Work Item Tracking

- API Version:
    - 7.2

Gets the results of the query given its WIQL.

```http
POST https://dev.azure.com/{organization}/{project}/_apis/wit/wiql?api-version=7.2
```

## URI Parameters

| Name | In | Required | Type | Description |
| --- | --- | --- | --- | --- |
| organization | path | True | string | The name of the Azure DevOps organization. |
| project | path | True | string | Project ID or project name. |
| $top | query | | integer | Maximum number of results. Default 100, max 200. |
| timePrecision | query | | boolean | Whether or not to use time precision. |

## Request Body

| Name | Required | Type | Description |
| --- | --- | --- | --- |
| query | True | string | The WIQL text of the query. |

## Responses

| Name | Type | Description |
| --- | --- | --- |
| 200 OK | WorkItemQueryResult | successful operation |

## Pagination and continuationToken

When a query returns more results than the page size, the response includes a `continuationToken` field. To retrieve the next page, include the token in the next request:

```http
POST https://dev.azure.com/{organization}/{project}/_apis/wit/wiql?continuationToken={token}&api-version=7.2
```

The `continuationToken` is an opaque string. Do not parse or construct it manually. It expires after 24 hours.

## Examples

### Execute a WIQL query

#### Sample Request

```json
{
  "query": "Select [System.Id], [System.Title], [System.State] From WorkItems Where [System.WorkItemType] = 'Bug' AND [State] <> 'Closed' AND [State] <> 'Resolved' ORDER BY [Microsoft.VSTS.Common.Priority] asc, [System.CreatedDate] desc"
}
```

#### Sample Response

```json
{
  "queryType": "flat",
  "queryResultType": "workItem",
  "asOf": "2026-02-01T12:00:00Z",
  "columns": [
    {"referenceName": "System.Id", "name": "ID", "url": "..."},
    {"referenceName": "System.Title", "name": "Title", "url": "..."}
  ],
  "workItems": [
    {"id": 42, "url": "https://dev.azure.com/..."},
    {"id": 43, "url": "https://dev.azure.com/..."}
  ]
}
```
