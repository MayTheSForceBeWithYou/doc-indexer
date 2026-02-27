---
source_url: "https://learn.microsoft.com/en-us/rest/api/azure/devops/git/pull-requests/get-pull-request?view=azure-devops-rest-7.2"
fetched_at: "2026-02-26T10:00:00Z"
title: "Pull Requests - Get Pull Request | Microsoft Learn"
site: "ado-rest"
content_hash: "sha256:def456"
extractor: "copy_markdown"
---

In this article

# Pull Requests - Get Pull Request

Article • 01/15/2024

5 minutes to read

Retrieve a pull request.

```http
GET https://dev.azure.com/{organization}/{project}/_apis/git/repositories/{repositoryId}/pullrequests/{pullRequestId}?api-version=7.2
```

## URI Parameters

| Name | In | Required | Type | Description |
| --- | --- | --- | --- | --- |
| organization | path | True | string | The name of the Azure DevOps organization. |
| pullRequestId | path | True | integer | The ID of the pull request. |

## Request Body

None required.

## Responses

| Name | Type | Description |
| --- | --- | --- |
| 200 OK | GitPullRequest | successful operation |

## Related

- [Create Pull Request](/en-us/rest/api/azure/devops/git/pull-requests/create)
- [List Pull Requests](/en-us/rest/api/azure/devops/git/pull-requests/get-pull-requests)

## In this article

- URI Parameters
- Responses

Back to top

Feedback
