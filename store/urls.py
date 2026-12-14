from django.urls import path
from . import views

app_name = 'store'

urlpatterns = [
    path('', views.index, name='index'),
    path('product/<slug:slug>/', views.product_detail, name='product_detail'),
    path('cart/', views.cart_view, name='cart_view'),
    path('cart/add/<int:product_id>/', views.cart_add, name='cart_add'),
    path('cart/add-pack/<slug:slug>/', views.cart_add_combo_pack, name='cart_add_combo_pack'),
    path('cart/remove/<int:product_id>/', views.cart_remove, name='cart_remove'),
    path('cart/update-ajax/', views.cart_update_ajax, name='cart_update_ajax'),
    path('cart/apply-coupon/', views.apply_coupon_ajax, name='apply_coupon_ajax'),
    path('cart/remove-coupon/', views.remove_coupon_ajax, name='remove_coupon_ajax'),
    path('checkout/', views.checkout, name='checkout'),
    path('shipping-calc/', views.shipping_calc_ajax, name='shipping_calc_ajax'),
    path('order/success/<str:order_number>/', views.order_success, name='order_success'),
    path('track/', views.order_track, name='order_track'),
    path('story-and-faq/', views.about_story, name='about_story'),
    path('policies/', views.policies_view, name='policies'),
    path('reviews/', views.reviews_view, name='reviews'),
    path('meta-catalog.csv', views.meta_catalog_csv, name='meta_catalog_csv'),
    path('sitemap.xml', views.sitemap_xml, name='sitemap_xml'),
    path('robots.txt', views.robots_txt, name='robots_txt'),
    path('404/', views.custom_404_view, name='custom_404'),
    path('500/', views.custom_500_view, name='custom_500'),
    path('api/pathao/webhook/', views.pathao_webhook, name='pathao_webhook'),
    path('api/steadfast/webhook/', views.steadfast_webhook, name='steadfast_webhook'),
    path('api/courier-live-status/<str:order_number>/', views.courier_live_status_ajax, name='courier_live_status_ajax'),
    path('api/meta/view-content/', views.meta_view_content_capi_ajax, name='meta_view_content_capi_ajax'),
]

