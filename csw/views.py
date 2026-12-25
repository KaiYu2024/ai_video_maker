from django.shortcuts import render
from core.models import Menu
from django.contrib.auth.decorators import login_required

@login_required
def menu(request):
    # 获取所有启用的父菜单项，并预加载子菜单项以提高性能
    menus = Menu.objects.filter(parent__isnull=True, is_active=True).prefetch_related('children').order_by("order")
    
    # 为每个菜单项获取启用的子菜单项（通过添加一个临时属性）
    for menu_item in menus:
        menu_item.filtered_children = menu_item.children.filter(is_active=True).order_by('order')
    
    print(menus)
    print('menu')
    return render(request, "menu.html", {"menus": menus})



def home(request):
    return render(request, "home.html", {"params": {}})    


    