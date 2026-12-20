//go:build windows && amd64

package main

// Numeric ABI metadata generated from Microsoft.Web.WebView2 v1.0.4258.31.
const (
	slotViewgetSettings                          = 3
	slotViewNavigate                             = 5
	slotViewaddNavigationStarting                = 7
	slotViewaddFrameNavigationStarting           = 17
	slotViewaddNavigationCompleted               = 15
	slotViewaddNewWindowRequested                = 44
	slotViewaddPermissionRequested               = 23
	slotViewaddProcessFailed                     = 25
	slotViewaddWebResourceRequested              = 55
	slotViewAddWebResourceRequestedFilter        = 57
	slotControllerputIsVisible                   = 4
	slotControllerputBounds                      = 6
	slotControllergetZoomFactor                  = 7
	slotControllerputZoomFactor                  = 8
	slotControlleraddZoomFactorChanged           = 9
	slotControllerremoveZoomFactorChanged        = 10
	slotControllerClose                          = 24
	slotControllergetCoreWebView2                = 25
	slotEnvCreateCoreWebView2Controller          = 3
	slotEnvCreateWebResourceResponse             = 4
	slotSettingsputIsWebMessageEnabled           = 6
	slotSettingsputAreDevToolsEnabled            = 12
	slotSettingsputAreDefaultContextMenusEnabled = 14
	slotSettingsputAreHostObjectsAllowed         = 16
	slotSettingsputIsZoomControlEnabled          = 18
	slotSettings5putIsPinchZoomEnabled           = 30
	slotSettingsputIsStatusBarEnabled            = 10
	slotSettingsputIsBuiltInErrorPageEnabled     = 20
	slotStartArgsgetUri                          = 3
	slotStartArgsputCancel                       = 8
	slotWindowArgsputHandled                     = 6
	slotPermissionArgsputState                   = 7
	slotResourceArgsgetRequest                   = 3
	slotResourceArgsputResponse                  = 5
	slotRequestgetUri                            = 3
	slotDownloadArgsputCancel                    = 5
	slotDownloadArgsputHandled                   = 9
	slotDoneArgsgetIsSuccess                     = 3
	slotView4addDownloadStarting                 = 75
	iidEnvironment                               = "{4e8a3389-c9d8-4bd2-b6b5-124fee6cc14d}"
	iidController                                = "{6c4819f3-c9b7-4260-8127-c9f5bde7f68c}"
	iidNavigationStart                           = "{9adbe429-f36d-432b-9ddc-f8881fbd76e3}"
	iidNewWindow                                 = "{d4c185fe-c81c-4989-97af-2d3fa7ab5651}"
	iidResource                                  = "{ab00b74c-15f1-4646-80e8-e76341d25d71}"
	iidDownload                                  = "{efedc989-c396-41ca-83f7-07f845a55724}"
	iidPermission                                = "{15e1c6a3-c72a-4df3-91d7-d097fbec6bfd}"
	iidNavigationDone                            = "{d33a35bf-1c49-4f98-93ab-006e0533fe1c}"
	iidProcessFailed                             = "{79e0aea4-990b-42d9-aa1d-0fcc2e5bc7f1}"
	iidCoreView4                                 = "{20d02d59-6df2-42dc-bd06-f98a694b1302}"
	iidSettings5                                 = "{183e7052-1d03-43a0-ab99-98e043b66b39}"
	iidZoomFactorChanged                         = "{b52d71d6-c4df-4543-a90c-64a3e60f38cb}"
)
